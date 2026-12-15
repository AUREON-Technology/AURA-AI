import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

/// What Code's New button can start.
enum CodeNewChoice { session, build, voice }

/// The sheet Code's New button opens: a session (on the person's computer or in the cloud), a
/// build (a whole job handed to the agent), or a task described by voice. Returns the choice, or
/// null when the sheet was closed. Starting any of them is the next page's job.
Future<CodeNewChoice?> showCodeNewSheet(BuildContext context) {
  return showModalBottomSheet<CodeNewChoice>(
    context: context,
    showDragHandle: true,
    builder: (context) {
      final l10n = context.l10n;
      Widget row(CodeNewChoice choice, IconData icon, String title, String subtitle) => AuraListTile(
            key: ValueKey('code-new-${choice.name}'),
            icon: icon,
            title: title,
            subtitle: subtitle,
            onTap: () => Navigator.of(context).pop(choice),
          );
      return SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(AuraSpacing.md, 0, AuraSpacing.md, AuraSpacing.md),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Padding(
                padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.sm, 0, AuraSpacing.sm, AuraSpacing.sm),
                child: Text(l10n.codeNewSheetTitle, style: Theme.of(context).textTheme.titleMedium),
              ),
              row(CodeNewChoice.session, Icons.terminal, l10n.codeNewSession, l10n.codeNewSessionHint),
              row(CodeNewChoice.build, Icons.construction_outlined, l10n.codeNewBuild, l10n.codeNewBuildHint),
              row(CodeNewChoice.voice, Icons.mic_none, l10n.codeNewVoice, l10n.codeNewVoiceHint),
            ],
          ),
        ),
      );
    },
  );
}
