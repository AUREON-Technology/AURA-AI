import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/idempotency.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/agent_task_repository.dart';
import '../data/github_integration_repository.dart';
import 'engineer_consent_sheet.dart';

/// Picks files to attach; `(name, bytes)` each. A provider so tests can stand in for the picker.
final projectFilePickerProvider = Provider<Future<List<(String, Uint8List)>> Function()>(
  (ref) => () async {
    final picked = await FilePicker.platform.pickFiles(allowMultiple: true, withData: true);
    return [
      for (final file in picked?.files ?? const <PlatformFile>[])
        if (file.bytes != null) (file.name, file.bytes!),
    ];
  },
);

/// The server's limit on a task's description (`TaskCreateRequest.goal`).
const kProjectSpecMaxChars = 32000;

final _branchPattern = RegExp(r'^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}(?<![./])$');

/// Start a project (ADR-064, UX-01/02/09): the spec, files of any type, where the code goes, and
/// where it runs. It goes to the analyst, whose plan the person approves before anything is built
/// (owner decision D-6).
class NewProjectPage extends ConsumerStatefulWidget {
  const NewProjectPage({super.key});

  @override
  ConsumerState<NewProjectPage> createState() => _NewProjectPageState();
}

class _PendingFile {
  _PendingFile(this.name, this.bytes);

  final String name;
  final Uint8List bytes;
  TaskAttachment? uploaded;
  bool failed = false;

  /// Why it failed, in the person's words (too large, or the server's own reason); null when the
  /// cause is not known more precisely than "failed".
  String? error;

  bool get uploading => uploaded == null && !failed;
}

class _NewProjectPageState extends ConsumerState<NewProjectPage> {
  final _spec = TextEditingController();
  final _base = TextEditingController();
  final List<_PendingFile> _files = [];
  bool _useRepo = false;
  String? _repo;
  String _target = 'cloud';
  bool _submitting = false;

  /// The chosen target, unless that is This computer and no computer is connected.
  String get _effectiveTarget =>
      _target == 'desktop' && ref.read(runtimeConnectedProvider).value == false ? 'cloud' : _target;

  @override
  void dispose() {
    _spec.dispose();
    _base.dispose();
    super.dispose();
  }

  Future<void> _attach() async {
    final picked = await ref.read(projectFilePickerProvider)();
    for (final (name, bytes) in picked) {
      final file = _PendingFile(name, bytes);
      setState(() => _files.add(file));
      await _upload(file);
    }
  }

  Future<void> _upload(_PendingFile file) async {
    setState(() {
      file.failed = false;
      file.error = null;
    });
    final l10n = context.l10n;
    // Said before sending: a file over the limit would be refused by the gateway (or by nginx before
    // it) after the whole upload, with nothing the person could act on.
    final limit = await ref.read(taskAttachmentLimitProvider.future);
    if (limit != null && file.bytes.length > limit) {
      if (mounted) setState(() => _fail(file, l10n.attachTooLarge(_megabytes(limit))));
      return;
    }
    try {
      final result = await ref.read(taskAttachmentUploaderProvider)(file.name, file.bytes);
      if (mounted) setState(() => file.uploaded = result);
    } catch (error) {
      if (!mounted) return;
      // 413 is nginx's answer to a body over its cap; a 422 with `limit_bytes` is the gateway's.
      final reported = error is AuraApiError ? error.details['limit_bytes'] : null;
      final tooLarge = error is AuraApiError && (error.statusCode == 413 || reported is num);
      final bound = reported is num ? reported.toInt() : limit;
      setState(() => _fail(
            file,
            tooLarge && bound != null ? l10n.attachTooLarge(_megabytes(bound)) : AuraFailure.from(error).message,
          ));
    }
  }

  void _fail(_PendingFile file, String message) {
    file.failed = true;
    file.error = message;
  }

  /// `25000000` -> `25 MB`, `1500000` -> `1.5 MB` (decimal megabytes, as the limit is set in bytes).
  String _megabytes(int bytes) {
    final mb = bytes / 1000000;
    return '${mb == mb.roundToDouble() ? mb.toInt() : mb.toStringAsFixed(1)} MB';
  }

  bool get _baseValid => _base.text.trim().isEmpty || _branchPattern.hasMatch(_base.text.trim());

  bool get _canSubmit =>
      !_submitting &&
      _spec.text.trim().isNotEmpty &&
      _spec.text.length <= kProjectSpecMaxChars &&
      !_files.any((f) => f.uploading) &&
      _baseValid &&
      (!_useRepo || _repo != null);

  Future<void> _submit() async {
    if (!_canSubmit) return;
    // The analyst's planning is Engineer work and can reach the Engineer's model, so it needs the
    // same consent (the server refuses without it). Not now: nothing is sent.
    if (!await ensureEngineerConsent(context, ref) || !mounted) return;
    setState(() => _submitting = true);
    final l10n = context.l10n;
    try {
      final accepted = await ref.read(agentTaskRepositoryProvider).submit(
            goal: _spec.text.trim(),
            clientRequestId: newIdempotencyKey(),
            persona: 'analyst',
            attachments: [for (final f in _files) if (f.uploaded != null) f.uploaded!.id],
            delivery: {
              'target': _effectiveTarget,
              if (_useRepo) 'repo': _repo,
              if (_useRepo && _base.text.trim().isNotEmpty) 'base': _base.text.trim(),
            },
          );
      ref.invalidate(agentTasksProvider);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(l10n.newProjectSubmitted)));
      context.go('/engineer-tasks/${accepted.task.id}');
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(AuraFailure.from(error).message)));
      }
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final text = Theme.of(context).textTheme;
    final over = _spec.text.length > kProjectSpecMaxChars;
    // Only a definite "not connected" disables This computer; an unknown answer (no Engineer
    // grant, offline) leaves it selectable with the pairing note (ADR-066).
    final desktopOffline = ref.watch(runtimeConnectedProvider).value == false;
    final target = _effectiveTarget;

    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(backgroundColor: palette.background, title: Text(l10n.newProjectTitle)),
      body: ListView(
        key: const ValueKey('new-project-list'),
        padding: const EdgeInsets.all(AuraSpacing.md),
        children: [
          AuraSectionHeader(title: l10n.newProjectSpecLabel),
          AuraTextField(
            key: const ValueKey('new-project-spec'),
            controller: _spec,
            hintText: l10n.newProjectSpecHint,
            maxLines: 10,
            onChanged: (_) => setState(() {}),
          ),
          const SizedBox(height: AuraSpacing.xs),
          Align(
            alignment: AlignmentDirectional.centerEnd,
            child: Text(
              over ? l10n.newProjectTooLong(kProjectSpecMaxChars) : l10n.newProjectCounter(_spec.text.length, kProjectSpecMaxChars),
              key: const ValueKey('new-project-counter'),
              style: text.labelSmall?.copyWith(color: over ? palette.danger : palette.textSecondary),
            ),
          ),
          const SizedBox(height: AuraSpacing.lg),
          AuraSectionHeader(title: l10n.newProjectFilesHeading),
          Text(l10n.newProjectAttachNote, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
          const SizedBox(height: AuraSpacing.sm),
          for (final file in _files) _FileRow(file: file, onRemove: () => setState(() => _files.remove(file)), onRetry: () => _upload(file)),
          AuraButton(
            key: const ValueKey('new-project-attach'),
            label: l10n.newProjectAttach,
            icon: Icons.attach_file,
            variant: AuraButtonVariant.secondary,
            onPressed: _submitting ? null : _attach,
          ),
          const SizedBox(height: AuraSpacing.lg),
          AuraSectionHeader(title: l10n.newProjectRunsHeading),
          SegmentedButton<String>(
            key: const ValueKey('new-project-target'),
            segments: [
              ButtonSegment(value: 'cloud', icon: const Icon(Icons.cloud_outlined), label: Text(l10n.newProjectRunsCloud)),
              ButtonSegment(
                value: 'desktop',
                icon: const Icon(Icons.computer),
                label: Text(l10n.newProjectRunsDesktop),
                enabled: !desktopOffline,
              ),
            ],
            selected: {target},
            onSelectionChanged: (value) => setState(() => _target = value.first),
          ),
          if (desktopOffline)
            Padding(
              key: const ValueKey('new-project-desktop-offline'),
              padding: const EdgeInsets.only(top: AuraSpacing.xs),
              child: Text(l10n.newProjectRunsDesktopOffline, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
            )
          else if (target == 'desktop')
            Padding(
              padding: const EdgeInsets.only(top: AuraSpacing.xs),
              child: Text(l10n.newProjectRunsDesktopNote, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
            ),
          const SizedBox(height: AuraSpacing.lg),
          AuraSectionHeader(title: l10n.newProjectDeliveryHeading),
          SwitchListTile(
            key: const ValueKey('new-project-use-repo'),
            contentPadding: EdgeInsets.zero,
            title: Text(l10n.newProjectUseRepo),
            subtitle: Text(
              _useRepo
                  ? l10n.newProjectUseRepoNote
                  : (target == 'cloud' ? l10n.newProjectNoRepoCloud : l10n.newProjectNoRepoDesktop),
            ),
            value: _useRepo,
            onChanged: (value) => setState(() => _useRepo = value),
          ),
          if (_useRepo) ..._repoFields(context),
          const SizedBox(height: AuraSpacing.lg),
          AuraButton(
            key: const ValueKey('new-project-submit'),
            label: l10n.newProjectSubmit,
            icon: Icons.send_outlined,
            loading: _submitting,
            expand: true,
            onPressed: _canSubmit ? _submit : null,
          ),
        ],
      ),
    );
  }

  List<Widget> _repoFields(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final repos = ref.watch(githubRepositoriesProvider);
    return [
      repos.when(
        loading: () => const Padding(
          padding: EdgeInsets.all(AuraSpacing.sm),
          child: Center(child: CircularProgressIndicator()),
        ),
        error: (error, _) => Text(AuraFailure.from(error).message, style: TextStyle(color: palette.danger)),
        data: (list) {
          if (list == null) {
            return AuraButton(
              key: const ValueKey('new-project-connect-github'),
              label: l10n.newProjectConnectGithub,
              icon: Icons.link,
              variant: AuraButtonVariant.secondary,
              onPressed: () => context.push('/github-connect'),
            );
          }
          if (list.isEmpty) return Text(l10n.newProjectNoRepos);
          return DropdownButtonFormField<String>(
            key: const ValueKey('new-project-repo'),
            initialValue: _repo,
            isExpanded: true,
            decoration: InputDecoration(labelText: l10n.newProjectRepoLabel),
            items: [
              for (final repo in list)
                DropdownMenuItem(value: repo.fullName, child: Text(repo.fullName, overflow: TextOverflow.ellipsis)),
            ],
            onChanged: (value) => setState(() => _repo = value),
          );
        },
      ),
      const SizedBox(height: AuraSpacing.sm),
      AuraTextField(
        key: const ValueKey('new-project-base'),
        controller: _base,
        label: l10n.newProjectBaseLabel,
        hintText: l10n.newProjectBaseHint,
        errorText: _baseValid ? null : l10n.newProjectBaseInvalid,
        onChanged: (_) => setState(() {}),
      ),
    ];
  }
}

class _FileRow extends StatelessWidget {
  const _FileRow({required this.file, required this.onRemove, required this.onRetry});

  final _PendingFile file;
  final VoidCallback onRemove;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final status = file.uploaded?.status;
    final (icon, color, word) = file.failed
        ? (Icons.error_outline, palette.danger, l10n.attachStatusFailed)
        : file.uploading
            ? (Icons.upload_outlined, palette.textSecondary, l10n.attachStatusUploading)
            : switch (status) {
                'read' => (Icons.check_circle_outline, palette.success, l10n.attachStatusRead),
                'partly_read' => (Icons.rule, palette.warning, l10n.attachStatusPartly),
                _ => (Icons.visibility_off_outlined, palette.warning, l10n.attachStatusUnreadable),
              };
    return Padding(
      key: ValueKey('new-project-file-${file.name}'),
      padding: const EdgeInsets.only(bottom: AuraSpacing.xs),
      child: Semantics(
        label: '${file.name}: $word${file.error == null ? '' : '. ${file.error}'}',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, size: 18, color: color),
                const SizedBox(width: AuraSpacing.xs),
                Expanded(child: Text(file.name, overflow: TextOverflow.ellipsis)),
                Text(word, key: ValueKey('new-project-file-${file.name}-status'), style: Theme.of(context).textTheme.labelSmall?.copyWith(color: color)),
                if (file.failed)
                  IconButton(tooltip: l10n.attachRetry, icon: const Icon(Icons.refresh), onPressed: onRetry),
                IconButton(tooltip: l10n.attachRemove, icon: const Icon(Icons.close), onPressed: file.uploading ? null : onRemove),
              ],
            ),
            if (file.error != null)
              Padding(
                padding: const EdgeInsetsDirectional.only(start: 26),
                child: Text(
                  file.error!,
                  key: ValueKey('new-project-file-${file.name}-error'),
                  style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.danger),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
