/// `/` actions and `@` mentions for the IDE chat composer (spec 2026-12-04 s.6, "Chat").
///
/// The logic is plain functions so it is tested without a widget: [triggerAt] finds what the
/// person is typing, [applySuggestion] rewrites the text, and [expandMentions] turns `@problems`
/// and `@changes` into the real content at send time, so the model gets what the label names and
/// not just the word.
library;

import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/l10n/l10n.dart';

enum SuggestionKind { action, mention }

enum ChatAction { explain, fix, tests, docs, newChat, clear }

enum ChatMention { file, folder, terminal, changes, problems }

/// Mentions that name something the panel can read today. The rest are shown greyed.
const kLiveMentions = {ChatMention.changes, ChatMention.problems};

/// Text typed after the trigger, and where the trigger sits.
class SuggestionTrigger {
  const SuggestionTrigger(this.kind, this.query, this.start);
  final SuggestionKind kind;
  final String query;

  /// Offset of the `/` or `@` character.
  final int start;
}

/// What the person is typing at [cursor]: `/word` only when the `/` opens the message (so a path
/// such as `src/main` never triggers), `@word` at the start of any word. Null otherwise.
SuggestionTrigger? triggerAt(String text, int cursor) {
  if (cursor < 0 || cursor > text.length) return null;
  var i = cursor;
  while (i > 0 && !RegExp(r'\s').hasMatch(text[i - 1])) {
    i--;
  }
  if (i >= text.length || i >= cursor) return null;
  final token = text.substring(i, cursor);
  if (token.startsWith('/') && i == 0 && !token.substring(1).contains('/')) {
    return SuggestionTrigger(SuggestionKind.action, token.substring(1).toLowerCase(), i);
  }
  if (token.startsWith('@') && !token.substring(1).contains('@')) {
    return SuggestionTrigger(SuggestionKind.mention, token.substring(1).toLowerCase(), i);
  }
  return null;
}

String actionKey(ChatAction a) => switch (a) {
      ChatAction.newChat => 'new',
      _ => a.name,
    };

String mentionKey(ChatMention m) => switch (m) {
      ChatMention.changes => 'changes',
      _ => m.name,
    };

List<ChatAction> matchingActions(String query) =>
    [for (final a in ChatAction.values) if (actionKey(a).startsWith(query)) a];

List<ChatMention> matchingMentions(String query) =>
    [for (final m in ChatMention.values) if (mentionKey(m).startsWith(query)) m];

/// The prompt a prose action starts, left open for the person to finish.
String actionPrompt(ChatAction a) => switch (a) {
      ChatAction.explain => 'Explain ',
      ChatAction.fix => 'Fix ',
      ChatAction.tests => 'Write tests for ',
      ChatAction.docs => 'Write documentation for ',
      ChatAction.newChat || ChatAction.clear => '',
    };

/// [text] with the trigger at [trigger] (through [cursor]) replaced by [insert]. Returns the new
/// text and the cursor after the insertion.
(String, int) applySuggestion(String text, int cursor, SuggestionTrigger trigger, String insert) {
  final next = text.replaceRange(trigger.start, cursor, insert);
  return (next, trigger.start + insert.length);
}

/// Replaces `@problems` and `@changes` (whole words) with fenced blocks of what they name. A
/// mention with nothing behind it says so instead of vanishing, so the model is not left
/// guessing what the word meant. Other `@words` are left as typed.
String expandMentions(
  String text, {
  required Map<String, List<Diagnostic>> problems,
  required List<GitFileChange> changes,
}) {
  var out = text;
  out = out.replaceAllMapped(RegExp(r'(?<![\w@])@problems\b'), (_) {
    final lines = <String>[
      for (final e in problems.entries)
        for (final d in e.value) '${e.key}:${d.range.startLine}: ${d.severity.name}: ${d.message}',
    ];
    return '\n```text\n${lines.isEmpty ? '(no problems reported)' : lines.join('\n')}\n```\n';
  });
  out = out.replaceAllMapped(RegExp(r'(?<![\w@])@changes\b'), (_) {
    final lines = [for (final c in changes) '${c.indexStatus}${c.worktreeStatus} ${c.path}'];
    return '\n```text\n${lines.isEmpty ? '(no uncommitted changes)' : lines.join('\n')}\n```\n';
  });
  return out;
}

String actionLabel(BuildContext context, ChatAction a) {
  final l = context.l10n;
  return switch (a) {
    ChatAction.explain => l.chatActionExplain,
    ChatAction.fix => l.chatActionFix,
    ChatAction.tests => l.chatActionTests,
    ChatAction.docs => l.chatActionDocs,
    ChatAction.newChat => l.chatActionNew,
    ChatAction.clear => l.chatActionClear,
  };
}

String mentionLabel(BuildContext context, ChatMention m) {
  final l = context.l10n;
  return switch (m) {
    ChatMention.file => l.chatMentionFile,
    ChatMention.folder => l.chatMentionFolder,
    ChatMention.terminal => l.chatMentionTerminal,
    ChatMention.changes => l.chatMentionChanges,
    ChatMention.problems => l.chatMentionProblems,
  };
}

/// The list shown above the composer while a trigger is being typed. Rebuilds with [controller].
class ComposerSuggestions extends StatelessWidget {
  const ComposerSuggestions({
    super.key,
    required this.controller,
    required this.onAction,
  });

  final TextEditingController controller;

  /// Called for `/new` and `/clear`, which do something other than edit the text.
  final void Function(ChatAction action) onAction;

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<TextEditingValue>(
      valueListenable: controller,
      builder: (context, value, _) {
        final trigger = triggerAt(value.text, value.selection.isValid ? value.selection.baseOffset : -1);
        if (trigger == null) return const SizedBox.shrink();
        final palette = AuraPalette.of(context);
        final rows = <Widget>[];
        void insert(String text) {
          final (next, at) = applySuggestion(value.text, value.selection.baseOffset, trigger, text);
          controller.value = TextEditingValue(text: next, selection: TextSelection.collapsed(offset: at));
        }

        if (trigger.kind == SuggestionKind.action) {
          for (final a in matchingActions(trigger.query)) {
            rows.add(ListTile(
              key: Key('chat-action-${actionKey(a)}'),
              dense: true,
              title: Text('/${actionKey(a)}  ${actionLabel(context, a)}'),
              onTap: () {
                if (a == ChatAction.newChat || a == ChatAction.clear) {
                  insert('');
                  onAction(a);
                } else {
                  insert(actionPrompt(a));
                }
              },
            ));
          }
        } else {
          for (final m in matchingMentions(trigger.query)) {
            final label = '@${mentionKey(m)}  ${mentionLabel(context, m)}';
            rows.add(
              kLiveMentions.contains(m)
                  ? ListTile(
                      key: Key('chat-mention-${mentionKey(m)}'),
                      dense: true,
                      title: Text(label),
                      onTap: () => insert('@${mentionKey(m)} '),
                    )
                  : AuraUnavailable(
                      label: mentionLabel(context, m),
                      child: ListTile(key: Key('chat-mention-${mentionKey(m)}'), dense: true, title: Text(label)),
                    ),
            );
          }
        }
        if (rows.isEmpty) return const SizedBox.shrink();
        return Semantics(
          container: true,
          label: context.l10n.chatSuggestionsLabel,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm),
            child: Material(
              color: palette.surfaceVariant,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(AuraRadius.md),
                side: BorderSide(color: palette.border),
              ),
              clipBehavior: Clip.antiAlias,
              child: Column(mainAxisSize: MainAxisSize.min, children: rows),
            ),
          ),
        );
      },
    );
  }
}
