import 'package:flutter/material.dart';

import '../../../../core/ai/chat_files/chat_files.dart' show ChatFileMode;
import '../../../../core/design_system/design_system.dart';
import '../../../../core/markdown/gated_markdown_link.dart';
import 'package:aura_client/l10n/l10n.dart';
import '../../data/answer_sources.dart';
import '../../data/turn_meta.dart';

/// The answer's sources as cards (2026-12-20): one per file or document, with a readable title,
/// the kind of thing it is and the place in it. The ones the answer used show; the rest fold under
/// "N more read, not used". Replaces the id-only citation chips.
class AnswerSourcesView extends StatefulWidget {
  const AnswerSourcesView({super.key, required this.sources, this.chatFiles = const []});

  final List<TurnSource> sources;
  final List<TurnChatFile> chatFiles;

  @override
  State<AnswerSourcesView> createState() => _AnswerSourcesViewState();
}

class _AnswerSourcesViewState extends State<AnswerSourcesView> {
  bool _open = false;

  @override
  Widget build(BuildContext context) {
    final split = splitSources(widget.sources);
    if (split.shown.isEmpty && split.folded.isEmpty) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return Column(
      key: const Key('answer-sources'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (split.shown.isNotEmpty) ...[
          Text(
            l10n.chatSourcesTitle,
            style: TextStyle(fontSize: 12, letterSpacing: 0.4, color: palette.textSecondary),
          ),
          const SizedBox(height: AuraSpacing.xs),
        ],
        for (final source in split.shown) ...[
          AnswerSourceCard(source: source, chatFiles: widget.chatFiles),
          const SizedBox(height: AuraSpacing.xs),
        ],
        if (split.folded.isNotEmpty) ...[
          TextButton.icon(
            key: const Key('answer-sources-more'),
            style: TextButton.styleFrom(
              padding: const EdgeInsets.symmetric(horizontal: 0, vertical: 2),
              visualDensity: VisualDensity.compact,
              foregroundColor: palette.brandOnSurfaceText,
            ),
            onPressed: () => setState(() => _open = !_open),
            icon: Icon(_open ? Icons.expand_less : Icons.expand_more, size: 18),
            label: Text(
              _open
                  ? l10n.chatSourcesHideUnused
                  : split.shown.isEmpty
                      ? l10n.chatSourcesOnlyUnused(split.folded.length)
                      : l10n.chatSourcesMoreUnused(split.folded.length),
              style: const TextStyle(fontSize: 13),
            ),
          ),
          if (_open)
            for (final source in split.folded) ...[
              AnswerSourceCard(source: source, chatFiles: widget.chatFiles, muted: true),
              const SizedBox(height: AuraSpacing.xs),
            ],
        ],
      ],
    );
  }
}

/// The words for a source: its title (or its kind, when the server had none) and one line on
/// what it is and where.
({String title, String subtitle, IconData icon}) describeSource(
  AppLocalizations l10n,
  TurnSource source, {
  List<TurnChatFile> chatFiles = const [],
}) {
  switch (source.kind) {
    case 'chat_file':
      final file = chatFiles.where((f) => f.name == source.title).firstOrNull;
      final mode = switch (file?.mode) {
        ChatFileMode.whole => l10n.chatSourceReadWhole,
        ChatFileMode.parts => l10n.chatSourceReadParts,
        _ => null,
      };
      return (
        title: source.title.isEmpty ? l10n.chatSourceAttachedFile : source.title,
        subtitle: mode == null ? l10n.chatSourceAttachedToChat : '${l10n.chatSourceAttachedToChat} · $mode',
        icon: Icons.attach_file,
      );
    case 'knowledge':
      return (
        title: source.title.isEmpty ? l10n.chatSourceDocument : source.title,
        subtitle: source.detail.isEmpty ? l10n.chatSourceKnowledge : '${l10n.chatSourceKnowledge} · ${source.detail}',
        icon: Icons.menu_book_outlined,
      );
    case 'library':
      return (
        title: source.title.isEmpty ? l10n.chatSourcePublicLibrary : source.title,
        subtitle: source.detail.isEmpty ? l10n.chatSourcePublicLibrary : '${l10n.chatSourcePublicLibrary} · ${source.detail}',
        icon: Icons.public,
      );
    case 'web' when source.site.isNotEmpty:
      return (
        title: source.title.isEmpty ? source.site : source.title,
        subtitle: '${source.site} · ${source.opened ?? false ? l10n.chatWebPageOpened : l10n.chatWebPageSeenOnly}',
        icon: Icons.language,
      );
    case 'web':
      return (
        title: source.title.isEmpty ? l10n.chatSourceWeb : source.title,
        subtitle: source.detail.isEmpty ? l10n.chatSourceWeb : '${l10n.chatSourceWeb} · ${source.detail}',
        icon: Icons.language,
      );
    default:
      return (title: source.title, subtitle: l10n.chatSourceFromRequest, icon: Icons.description_outlined);
  }
}

class AnswerSourceCard extends StatelessWidget {
  const AnswerSourceCard({super.key, required this.source, this.chatFiles = const [], this.muted = false});

  final TurnSource source;
  final List<TurnChatFile> chatFiles;
  final bool muted;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final words = describeSource(context.l10n, source, chatFiles: chatFiles);
    // A web page opens the way a link in an answer does: the address is shown first.
    final open = source.url.isEmpty ? null : () => openGatedMarkdownLink(context, words.title, source.url);
    return Semantics(
      label: '${source.n}. ${words.title}, ${words.subtitle}',
      button: open != null,
      onTap: open,
      excludeSemantics: true,
      child: InkWell(
        onTap: open,
        borderRadius: BorderRadius.circular(AuraRadius.sm),
        child: Container(
        key: ValueKey('answer-source-${source.n}'),
        constraints: const BoxConstraints(maxWidth: 420),
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: AuraSpacing.xs + 2),
        decoration: BoxDecoration(
          color: palette.surfaceVariant,
          borderRadius: BorderRadius.circular(AuraRadius.sm),
          border: Border.all(color: palette.border),
        ),
        child: Row(
          children: [
            Container(
              width: 20,
              height: 20,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: muted ? palette.surface : palette.brand.withValues(alpha: 0.22),
                borderRadius: BorderRadius.circular(AuraRadius.pill),
              ),
              child: Text(
                source.n.toString(),
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: muted ? palette.textSecondary : palette.brandOnSurfaceText,
                ),
              ),
            ),
            const SizedBox(width: AuraSpacing.sm),
            Icon(words.icon, size: 16, color: palette.textSecondary),
            const SizedBox(width: AuraSpacing.sm),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    words.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                      color: muted ? palette.textSecondary : palette.textPrimary,
                    ),
                  ),
                  Text(
                    words.subtitle,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12, color: palette.textSecondary),
                  ),
                ],
              ),
            ),
            if (open != null) ...[
              const SizedBox(width: AuraSpacing.xs),
              Icon(Icons.open_in_new, size: 14, color: palette.textSecondary),
            ],
          ],
        ),
      ),
      ),
    );
  }
}

/// The card a tapped `[n]` marker opens: the one source it points at.
Future<void> showAnswerSource(BuildContext context, TurnSource source, List<TurnChatFile> chatFiles) {
  return showModalBottomSheet<void>(
    context: context,
    showDragHandle: true,
    builder: (sheet) => SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
        child: AnswerSourceCard(source: source, chatFiles: chatFiles),
      ),
    ),
  );
}
