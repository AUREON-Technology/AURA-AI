import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/idempotency.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/core/routing/router.dart' show isReachableRoute;
import 'package:aura_client/features/chat/data/agents_repository.dart' show agentsProvider;
import 'package:aura_client/l10n/l10n.dart';

import '../data/agent_task_repository.dart';
import '../data/cloud_execution.dart';
import '../data/cloud_sessions_repository.dart' show cloudExecutionProvider;
import '../data/github_integration_repository.dart';
import 'cloud_consent_sheet.dart';
import 'cloud_refusal.dart';
import 'engineer_consent_sheet.dart';
import 'task_files.dart';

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

class _NewProjectPageState extends ConsumerState<NewProjectPage> {
  final _spec = TextEditingController();
  final _base = TextEditingController();
  final _files = TaskFiles();
  bool _useRepo = false;
  String? _repo;

  /// What the person picked; null until they do.
  String? _target;
  bool _submitting = false;

  /// Where the build may run, from what the server says it would accept: the cloud only when it is
  /// open to this person (`GET /agents` `execution`, as the new-session sheet does), and the computer
  /// unless it is known not to be connected. An unknown answer about the computer (no Engineer grant,
  /// offline) leaves it to be chosen, with the pairing note (ADR-066). It used to start on Cloud
  /// whoever asked, and the refusal came after the spec was written and the plan approved.
  ({bool cloud, bool desktop, String? target}) _places(CloudExecution cloud, bool? connected) {
    final cloudOk = cloud.cloudAvailable;
    final desktopOk = connected != false;
    final target = switch (_target) {
      'cloud' when cloudOk => 'cloud',
      'desktop' when desktopOk => 'desktop',
      _ when cloudOk => 'cloud',
      _ when desktopOk => 'desktop',
      _ => null,
    };
    return (cloud: cloudOk, desktop: desktopOk, target: target);
  }

  String? get _effectiveTarget =>
      _places(ref.read(cloudExecutionProvider), ref.read(runtimeConnectedProvider).value).target;

  /// The server has not said yet where a build may run.
  bool get _checkingPlaces =>
      (ref.read(agentsProvider).isLoading && !ref.read(agentsProvider).hasValue) ||
      (ref.read(runtimeConnectedProvider).isLoading && !ref.read(runtimeConnectedProvider).hasValue);

  /// The server decides again whether the cloud is open once they are back.
  Future<void> _connectGithub() async {
    await context.push('/github-connect');
    if (mounted) ref.invalidate(agentsProvider);
  }

  Future<void> _readCloudNotice() async {
    if (await showCloudConsentSheet(context) && mounted) ref.invalidate(agentsProvider);
  }

  @override
  void initState() {
    super.initState();
    _files.addListener(() => setState(() {}));
  }

  @override
  void dispose() {
    _files.dispose();
    _spec.dispose();
    _base.dispose();
    super.dispose();
  }

  bool get _baseValid => _base.text.trim().isEmpty || _branchPattern.hasMatch(_base.text.trim());

  bool get _canSubmit =>
      !_submitting &&
      !_checkingPlaces &&
      _effectiveTarget != null &&
      _spec.text.trim().isNotEmpty &&
      _spec.text.length <= kProjectSpecMaxChars &&
      !_files.uploading &&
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
            attachments: _files.ids,
            delivery: {
              'target': _effectiveTarget,
              if (_useRepo) 'repo': _repo,
              if (_useRepo && _base.text.trim().isNotEmpty) 'base': _base.text.trim(),
            },
          );
      ref.invalidate(agentTasksProvider);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(l10n.newProjectSubmitted)));
      // In this page's place, so Back leads to where the build was started from.
      context.pushReplacement('/engineer-tasks/${accepted.task.id}');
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
    final cloud = ref.watch(cloudExecutionProvider);
    final places = _places(cloud, ref.watch(runtimeConnectedProvider).value);
    ref.watch(agentsProvider); // For [_checkingPlaces].
    final target = places.target;
    final checking = _checkingPlaces;
    final desktopOffline = !places.desktop;
    final rules = ref.watch(taskAttachmentRulesProvider).value;
    // Only where the server says it takes every type does the page promise it.
    final anyFileMb = switch (rules) {
      (limit: final int limit, anyType: true) => limit ~/ (1024 * 1024),
      _ => null,
    };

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
          Text(
              anyFileMb == null ? l10n.newProjectAttachNote : l10n.newProjectAttachAny(anyFileMb),
              style: text.bodySmall?.copyWith(color: palette.textSecondary)),
          const SizedBox(height: AuraSpacing.sm),
          for (final file in _files.files)
            TaskFileRow(
              file: file,
              onRemove: () => _files.remove(file),
              onRetry: () => _files.upload(ref, l10n, file),
            ),
          AuraButton(
            key: const ValueKey('new-project-attach'),
            label: l10n.newProjectAttach,
            icon: Icons.attach_file,
            variant: AuraButtonVariant.secondary,
            onPressed: _submitting ? null : () => unawaited(_files.pick(ref, l10n)),
          ),
          const SizedBox(height: AuraSpacing.lg),
          AuraSectionHeader(title: l10n.newProjectRunsHeading),
          SegmentedButton<String>(
            key: const ValueKey('new-project-target'),
            // Nothing is chosen while neither can run it.
            emptySelectionAllowed: true,
            segments: [
              ButtonSegment(
                value: 'cloud',
                icon: const Icon(Icons.cloud_outlined),
                label: Text(l10n.newProjectRunsCloud),
                enabled: places.cloud,
              ),
              ButtonSegment(
                value: 'desktop',
                icon: const Icon(Icons.computer),
                label: Text(l10n.newProjectRunsDesktop),
                enabled: !desktopOffline,
              ),
            ],
            selected: {?target},
            onSelectionChanged: (value) => setState(() => _target = value.firstOrNull ?? _target),
          ),
          if (!places.cloud && !checking)
            Padding(
              key: const ValueKey('new-project-cloud-refused'),
              padding: const EdgeInsets.only(top: AuraSpacing.xs),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    cloud.known ? cloudRefusalText(l10n, cloud.reason) : l10n.engineerCloudNotOnServer,
                    style: text.bodySmall?.copyWith(color: palette.textSecondary),
                  ),
                  // The two reasons the person can do something about, as in the new-session sheet.
                  if (cloud.reason == 'github_not_connected')
                    TextButton(
                      key: const ValueKey('new-project-cloud-github'),
                      onPressed: _connectGithub,
                      child: Text(l10n.engineerCloudConnectGithub),
                    )
                  else if (cloud.reason == 'cloud_consent_required')
                    TextButton(
                      key: const ValueKey('new-project-cloud-notice'),
                      onPressed: _readCloudNotice,
                      child: Text(l10n.engineerCloudReadNotice),
                    ),
                ],
              ),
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
          if (target == null && !checking)
            Padding(
              key: const ValueKey('new-project-nowhere'),
              padding: const EdgeInsets.only(top: AuraSpacing.sm),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(l10n.newProjectRunsNowhere, style: text.bodyMedium?.copyWith(color: palette.warning)),
                  if (isReachableRoute('/engineer-remote-control', desktop: isDesktopIde))
                    TextButton(
                      key: const ValueKey('new-project-connect-computer'),
                      onPressed: () => unawaited(context.push('/engineer-remote-control')),
                      child: Text(l10n.engineerComputerPairOffer),
                    ),
                ],
              ),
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
                  : (target == 'desktop' ? l10n.newProjectNoRepoDesktop : l10n.newProjectNoRepoCloud),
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
