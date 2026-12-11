import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

/// One entry of the composer's slash menu (UX-11). Every entry opens something the composer
/// already offers as a button or menu item; none of them is sent to the model as a command.
@immutable
class ChatSlashCommand {
  const ChatSlashCommand({required this.keyword, required this.label, required this.icon, required this.run});

  /// What follows the slash, in English on every locale, so `/plan` is the same everywhere.
  final String keyword;
  final String label;
  final IconData icon;
  final VoidCallback run;

  /// The command as typed: a slash and the keyword.
  String get typed => '/$keyword';
}

/// The commands [text] asks for: none unless it is a slash followed by part of one word, and
/// then each command whose keyword or label starts with that part (case ignored).
List<ChatSlashCommand> matchSlashCommands(String text, List<ChatSlashCommand> commands) {
  if (!text.startsWith('/') || text.contains(RegExp(r'\s'))) return const [];
  final typed = text.substring(1).toLowerCase();
  return [
    for (final command in commands)
      if (command.keyword.startsWith(typed) || command.label.toLowerCase().startsWith(typed)) command,
  ];
}

/// The list shown above the field while a slash command is being typed. [selected] is the one
/// Enter runs; Up and Down move it.
class ChatSlashMenu extends StatelessWidget {
  const ChatSlashMenu({super.key, required this.commands, required this.selected, required this.onRun});

  final List<ChatSlashCommand> commands;
  final int selected;
  final ValueChanged<ChatSlashCommand> onRun;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Semantics(
      container: true,
      label: context.l10n.chatSlashMenuLabel,
      child: Container(
        key: const ValueKey('chat-slash-menu'),
        margin: const EdgeInsets.only(bottom: AuraSpacing.sm),
        decoration: BoxDecoration(
          color: palette.surface,
          border: Border.all(color: palette.border),
          borderRadius: BorderRadius.circular(AuraRadius.md),
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (var i = 0; i < commands.length; i++)
              Material(
                color: i == selected ? palette.surfaceVariant : Colors.transparent,
                child: InkWell(
                  key: ValueKey('chat-slash-${commands[i].keyword}'),
                  onTap: () => onRun(commands[i]),
                  child: Semantics(
                    selected: i == selected,
                    button: true,
                    child: Padding(
                      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
                      child: Row(
                        children: [
                          Icon(commands[i].icon, size: 18, color: palette.textSecondary),
                          const SizedBox(width: AuraSpacing.sm),
                          // The keyword is typed in Latin letters on every locale.
                          Directionality(
                            textDirection: TextDirection.ltr,
                            child: Text(
                              commands[i].typed,
                              style: AuraTypography.code(palette, fontSize: 13),
                            ),
                          ),
                          const SizedBox(width: AuraSpacing.md),
                          Expanded(
                            child: Text(
                              commands[i].label,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(color: palette.textPrimary),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
