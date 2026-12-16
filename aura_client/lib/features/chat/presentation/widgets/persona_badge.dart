import 'package:flutter/material.dart';
import '../../../../core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Small identity badge shown at the top of an assistant message, naming
/// which persona (aura_core/prompts/library.py's AGENT_PROMPT_IDS) answered
/// this specific turn. Purely presentational -- the caller resolves
/// [label]/[icon] from the message's stored `agentId` via
/// `features/chat/data/agents_repository.dart`'s lookup, so this widget has
/// no opinion on where persona metadata comes from.
///
/// [helpers] names the other agents that answered parts of an automatic turn (ADR-079); the
/// badge then reads "Finance Advisor, with help from Research Agent".
class PersonaBadge extends StatelessWidget {
  final String label;
  final IconData icon;
  final List<String> helpers;
  // The reply carries on a turn the person approved: "<agent> · after your approval".
  final bool afterApproval;

  const PersonaBadge({
    super.key,
    required this.label,
    required this.icon,
    this.helpers = const [],
    this.afterApproval = false,
  });

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final style = TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: palette.brandOnSurfaceText);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 14, color: palette.brandOnSurfaceText),
        const SizedBox(width: 4),
        Flexible(
          child: Text.rich(
            TextSpan(
              text: label,
              children: [
                if (afterApproval)
                  TextSpan(
                    text: context.l10n.chatAfterYourApproval,
                    style: style.copyWith(fontWeight: FontWeight.w400, color: palette.textSecondary),
                  ),
                if (helpers.isNotEmpty)
                  TextSpan(
                    text: '${context.l10n.chatListSeparator}${context.l10n.chatAgentHelpedBy(helpers.join(context.l10n.chatListSeparator))}',
                    style: style.copyWith(fontWeight: FontWeight.w400, color: palette.textSecondary),
                  ),
              ],
            ),
            key: const Key('persona-badge'),
            style: style,
          ),
        ),
      ],
    );
  }
}
