import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart' show agentsProvider;
import 'package:aura_client/features/chat/data/engineer_remote_folder.dart';
import 'package:aura_client/features/engineering/data/cloud_execution.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/features/engineering/data/computer_status.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'cloud_consent_sheet.dart';
import 'cloud_refusal.dart';
import 'cloud_repo_picker.dart';
import 'git_init_prompt.dart';
import 'github_connection_page.dart' show githubAuthorizeLauncherProvider;

/// What the new-session sheet hands back: the first message and the folder on the person's
/// computer it works in, or null for no code, or [cloudRepo] (`owner/name`) for a cloud session,
/// which is fixed at creation (ADR-072): then [workspaceRoot] is always null.
class NewSessionRequest {
  const NewSessionRequest({required this.message, this.workspaceRoot, this.cloudRepo});

  final String message;
  final String? workspaceRoot;
  final String? cloudRepo;
}

/// Asks where a new code session works and what it should do first. Null when closed.
Future<NewSessionRequest?> showNewSessionSheet(BuildContext context) => showModalBottomSheet<NewSessionRequest>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      builder: (_) => const _NewSessionSheet(),
    );

enum _Where { computer, cloud, noCode }

class _NewSessionSheet extends ConsumerStatefulWidget {
  const _NewSessionSheet();

  @override
  ConsumerState<_NewSessionSheet> createState() => _NewSessionSheetState();
}

class _NewSessionSheetState extends ConsumerState<_NewSessionSheet> {
  final _message = TextEditingController();

  /// Null until the person chooses. Until then the computer is chosen for them when it can be used,
  /// and nothing when it cannot: "no code" was picked silently before, so a session meant for the
  /// computer started without it.
  _Where? _where;
  String? _folder;
  String? _repo;

  @override
  void initState() {
    super.initState();
    // The page under this sheet keeps the last answer; what matters is the computer now.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) recheckComputer(ref);
    });
  }

  @override
  void dispose() {
    _message.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final check = watchComputer(ref);
    final remembered = ref.watch(engineerRemoteFolderChoiceProvider).value;
    final usable = check.ready ? check.folders : null;
    final cloud = ref.watch(cloudExecutionProvider);
    // A choice that can no longer be used is no choice.
    final where = switch (_where) {
      _Where.cloud when cloud.cloudAvailable => _Where.cloud,
      _Where.noCode => _Where.noCode,
      _ => usable != null ? _Where.computer : null,
    };
    // The folder remembered from before is preselected; choosing here does not change it.
    final String? path = usable == null || where != _Where.computer
        ? null
        : usable.roots.any((r) => r.path == _folder)
            ? _folder
            : effectiveRemoteFolder(usable, remembered);
    final notGit = usable?.roots.where((r) => r.path == path && r.isGit == false).firstOrNull;
    final ready = _message.text.trim().isNotEmpty &&
        switch (where) {
          _Where.cloud => _repo != null,
          _Where.computer => path != null,
          _Where.noCode => true,
          null => false,
        };

    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(l10n.engineerNewSession, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AuraSpacing.md),
            Text(l10n.engineerWhereLabel, style: TextStyle(fontSize: 12, color: palette.textSecondary)),
            _choice(
              label: check.name ?? l10n.engineerComputerUnnamed,
              note: _computerNote(l10n, check),
              noteColor: check.failed
                  ? palette.danger
                  : switch (check.state) {
                      ComputerState.ready => palette.success,
                      null || ComputerState.offline || ComputerState.nonePaired => palette.textSecondary,
                      _ => palette.warning,
                    },
              selected: where == _Where.computer,
              onTap: usable != null ? () => setState(() => _where = _Where.computer) : null,
            ),
            if (check.failed || (check.state != null && !check.ready)) _missingStep(check),
            if (usable != null && where == _Where.computer)
              Padding(
                padding: const EdgeInsetsDirectional.only(start: AuraSpacing.xl),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    for (final root in usable.roots)
                      _choice(
                        label: root.path,
                        isPath: true,
                        selected: root.path == path,
                        onTap: () => setState(() => _folder = root.path),
                      ),
                  ],
                ),
              ),
            if (notGit != null)
              CompactGitInitRow(
                key: ValueKey('git-init-${notGit.path}'),
                path: notGit.path,
                onInit: () async {
                  await ref.read(hostFoldersClientProvider).initGit(notGit.path);
                  ref.invalidate(hostFoldersProvider);
                },
              ),
            ..._cloudRows(cloud, where == _Where.cloud),
            _choice(
              label: l10n.engineerWhereNoCode,
              selected: where == _Where.noCode,
              onTap: () => setState(() => _where = _Where.noCode),
            ),
            const SizedBox(height: AuraSpacing.md),
            TextField(
              key: const ValueKey('new-session-message'),
              controller: _message,
              minLines: 2,
              maxLines: 6,
              textDirection: directionOfText(_message.text) ?? Directionality.of(context),
              onChanged: (_) => setState(() {}),
              decoration: InputDecoration(hintText: l10n.engineerFirstMessageHint),
            ),
            const SizedBox(height: AuraSpacing.md),
            AuraButton(
              key: const ValueKey('new-session-start'),
              label: l10n.engineerStartSession,
              onPressed: ready
                  ? () => Navigator.of(context).pop(NewSessionRequest(
                        message: _message.text.trim(),
                        workspaceRoot: path,
                        cloudRepo: where == _Where.cloud ? _repo : null,
                      ))
                  : null,
            ),
          ],
        ),
      ),
    );
  }

  String? _computerNote(AppLocalizations l10n, ComputerCheck check) {
    if (check.failed) return l10n.engineerDesktopCheckFailed;
    final state = check.state;
    return state == null ? l10n.engineerComputerChecking : computerStateLabel(l10n, state);
  }

  /// The one step that is left before a session can start on the computer, and a way to look again.
  Widget _missingStep(ComputerCheck check) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final state = check.state;
    final step = state == null ? null : computerNextStep(l10n, state);
    final checking = ref.watch(hostFoldersProvider).isLoading;
    return Container(
      key: const ValueKey('new-session-computer-step'),
      margin: const EdgeInsetsDirectional.only(start: AuraSpacing.xl, bottom: AuraSpacing.sm),
      padding: const EdgeInsets.fromLTRB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.md, 0),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.md),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (step != null) Text(step, style: TextStyle(fontSize: 13, color: palette.textPrimary)),
          Wrap(children: [
            if (state == ComputerState.nonePaired)
              TextButton(
                key: const ValueKey('new-session-pair'),
                onPressed: () => context.push('/engineer-remote-control'),
                child: Text(l10n.engineerComputerPairOffer),
              ),
            TextButton(
              key: const ValueKey('new-session-check-again'),
              onPressed: checking ? null : () => recheckComputer(ref),
              child: Text(l10n.engineerDesktopRefresh),
            ),
          ]),
        ],
      ),
    );
  }

  /// The Cloud choice, driven by what the server says it will accept (`GET /agents` `execution`,
  /// ADR-072 decision 7). Greyed *with the reason in words* whenever the server would refuse; an
  /// older server that sends no block keeps today's greyed row.
  List<Widget> _cloudRows(CloudExecution cloud, bool selected) {
    final l10n = context.l10n;
    final label = l10n.engineerWhereCloud;
    if (!cloud.known) {
      return [
        AuraUnavailable(
          label: label,
          child: _choice(label: label, note: l10n.engineerCloudNotOnServer, selected: false, onTap: () {}),
        ),
      ];
    }
    if (cloud.cloudAvailable) {
      return [
        _choice(label: label, selected: selected, onTap: () => setState(() => _where = _Where.cloud)),
        if (selected)
          Padding(
            padding: const EdgeInsetsDirectional.only(start: AuraSpacing.xl),
            child: CloudRepoPicker(selected: _repo, onSelected: (r) => setState(() => _repo = r)),
          ),
      ];
    }
    final reason = cloudRefusalText(l10n, cloud.reason);
    return switch (cloud.reason) {
      // The person can act on these: Connect GitHub, or read and accept the notice.
      'github_not_connected' => [
          _choice(label: label, note: reason, selected: false, onTap: null),
          Padding(
            padding: const EdgeInsetsDirectional.only(start: AuraSpacing.xl),
            child: Wrap(spacing: AuraSpacing.sm, children: [
              TextButton(
                key: const ValueKey('cloud-connect-github'),
                onPressed: () => ref.read(githubAuthorizeLauncherProvider)(),
                child: Text(l10n.engineerCloudConnectGithub),
              ),
              TextButton(
                key: const ValueKey('cloud-recheck'),
                onPressed: () => ref.invalidate(agentsProvider),
                child: Text(l10n.engineerCloudCheckAgain),
              ),
            ]),
          ),
        ],
      'cloud_consent_required' => [
          _choice(
            label: label,
            note: reason,
            selected: false,
            onTap: () async {
              final agreed = await showCloudConsentSheet(context);
              if (!agreed || !mounted) return;
              // The server decides again whether cloud is open now.
              ref.invalidate(agentsProvider);
              setState(() => _where = _Where.cloud);
            },
          ),
        ],
      _ => [_choice(label: label, note: reason, selected: false, onTap: null)],
    };
  }

  Widget _choice({
    required String label,
    required bool selected,
    required VoidCallback? onTap,
    String? note,
    Color? noteColor,
    bool isPath = false,
  }) {
    final palette = AuraPalette.of(context);
    return Semantics(
      selected: selected,
      child: ListTile(
        dense: true,
        contentPadding: EdgeInsets.zero,
        enabled: onTap != null,
        onTap: onTap,
        // A shape as well as a colour says which one is chosen.
        leading: Icon(
          selected ? Icons.radio_button_checked : Icons.radio_button_unchecked,
          color: selected ? palette.brand : palette.textSecondary,
          size: 20,
        ),
        // A path reads left to right whatever the app language.
        title: Text(label, textDirection: isPath ? TextDirection.ltr : null),
        subtitle: note == null ? null : Text(note, style: noteColor == null ? null : TextStyle(color: noteColor)),
      ),
    );
  }
}
