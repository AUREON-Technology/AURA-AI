import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/features/chat/data/engineer_remote_folder.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'git_init_prompt.dart';

/// What the new-session sheet hands back: the first message and the folder on the person's
/// computer it works in, or null for no code.
class NewSessionRequest {
  const NewSessionRequest({required this.message, this.workspaceRoot});

  final String message;
  final String? workspaceRoot;
}

/// Asks where a new code session works and what it should do first. Null when closed.
Future<NewSessionRequest?> showNewSessionSheet(BuildContext context) => showModalBottomSheet<NewSessionRequest>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      builder: (_) => const _NewSessionSheet(),
    );

enum _Where { computer, noCode }

class _NewSessionSheet extends ConsumerStatefulWidget {
  const _NewSessionSheet();

  @override
  ConsumerState<_NewSessionSheet> createState() => _NewSessionSheetState();
}

class _NewSessionSheetState extends ConsumerState<_NewSessionSheet> {
  final _message = TextEditingController();

  /// Null until the person chooses: then the computer when it can be used, else no code.
  _Where? _where;
  String? _folder;

  @override
  void dispose() {
    _message.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final folders = ref.watch(hostFoldersProvider);
    final remembered = ref.watch(engineerRemoteFolderChoiceProvider).value;

    final value = folders.value;
    final usable = value != null && value.state == HostFoldersState.available ? value : null;
    final checking = folders.isLoading && !folders.hasValue;
    final String? problem = folders.hasError && !folders.isLoading
        ? l10n.engineerDesktopCheckFailed
        : switch (value?.state) {
            HostFoldersState.notConnected => l10n.engineerDesktopNotConnected,
            HostFoldersState.remoteControlOff => l10n.engineerDesktopRemoteOff,
            HostFoldersState.noFolders => l10n.engineerDesktopNoFolders,
            HostFoldersState.available || null => null,
          };
    final where = usable != null ? (_where ?? _Where.computer) : _Where.noCode;
    // The folder remembered from before is preselected; choosing here does not change it.
    final String? path = usable == null || where != _Where.computer
        ? null
        : usable.roots.any((r) => r.path == _folder)
            ? _folder
            : effectiveRemoteFolder(usable, remembered);
    final notGit = usable?.roots.where((r) => r.path == path && r.isGit == false).firstOrNull;
    // Until the computer has answered, where the session would work is not known.
    final ready = _message.text.trim().isNotEmpty && (!checking || _where == _Where.noCode);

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
              label: l10n.engineerWhereComputer,
              note: problem,
              selected: where == _Where.computer,
              onTap: usable != null ? () => setState(() => _where = _Where.computer) : null,
            ),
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
            // Cloud sessions are not built yet.
            AuraUnavailable(
              label: l10n.engineerWhereCloud,
              child: _choice(label: l10n.engineerWhereCloud, selected: false, onTap: () {}),
            ),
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
                  ? () => Navigator.of(context)
                      .pop(NewSessionRequest(message: _message.text.trim(), workspaceRoot: path))
                  : null,
            ),
          ],
        ),
      ),
    );
  }

  Widget _choice({
    required String label,
    required bool selected,
    required VoidCallback? onTap,
    String? note,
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
        subtitle: note == null ? null : Text(note),
      ),
    );
  }
}
