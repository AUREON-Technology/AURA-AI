import 'package:flutter/material.dart';
import '../../../../core/design_system/design_system.dart';
import 'user_facing_citations.dart';

/// One citation label split into the parts a person reads: the document, its version and the
/// place in it. The kernel builds the label as `document@vN (location)` (`Chunk.citation()` in
/// `aura_core/domain/knowledge.py`); a label in any other shape keeps its whole text as the
/// document, so nothing is dropped.
@immutable
class CitationParts {
  const CitationParts({required this.document, this.version, this.location});

  final String document;
  final String? version;
  final String? location;

  static final _pattern = RegExp(r'^(.+?)(?:@v(\S+?))?(?:\s*\((.+)\))?$');

  factory CitationParts.parse(String label) {
    final text = label.trim();
    final match = _pattern.firstMatch(text);
    if (match == null) return CitationParts(document: text);
    final document = match.group(1)!.trim();
    if (document.isEmpty) return CitationParts(document: text);
    return CitationParts(document: document, version: match.group(2), location: match.group(3)?.trim());
  }
}

/// The sources the kernel retrieved for an assistant message, from the `citations`/`done` SSE
/// frames (`aura_core/kernel/kernel.py`), as numbered cards: the document's name, then its
/// version and the page or heading the passage came from. There is no score or snippet at this
/// layer, so the card shows only what the label says; the full label is in the tooltip and is
/// what a screen reader reads.
class CitationChips extends StatelessWidget {
  final List<String> citations;

  const CitationChips({super.key, required this.citations});

  @override
  Widget build(BuildContext context) {
    final visible = userFacingCitations(citations);
    if (visible.isEmpty) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);

    return Wrap(
      spacing: AuraSpacing.sm,
      runSpacing: AuraSpacing.sm,
      children: [
        for (var i = 0; i < visible.length; i++) _CitationCard(index: i + 1, label: visible[i], palette: palette),
      ],
    );
  }
}

class _CitationCard extends StatelessWidget {
  const _CitationCard({required this.index, required this.label, required this.palette});

  final int index;
  final String label;
  final AuraPalette palette;

  @override
  Widget build(BuildContext context) {
    final parts = CitationParts.parse(label);
    final detail = [
      if (parts.version != null) 'v${parts.version}',
      if (parts.location != null && parts.location!.isNotEmpty) parts.location!,
    ].join(' · ');
    return Tooltip(
      message: label,
      child: Semantics(
        label: label,
        excludeSemantics: true,
        child: Container(
          key: ValueKey('citation-card-$index'),
          constraints: const BoxConstraints(maxWidth: 260),
          padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: AuraSpacing.xs),
          decoration: BoxDecoration(
            color: palette.surfaceVariant,
            borderRadius: BorderRadius.circular(AuraRadius.sm),
            border: Border.all(color: palette.border),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: 20,
                height: 20,
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: palette.surface,
                  borderRadius: BorderRadius.circular(AuraRadius.pill),
                  border: Border.all(color: palette.border),
                ),
                child: Text(index.toString(), style: TextStyle(fontSize: 11, color: palette.textSecondary)),
              ),
              const SizedBox(width: AuraSpacing.sm),
              Icon(Icons.description_outlined, size: 14, color: palette.textSecondary),
              const SizedBox(width: 4),
              Flexible(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      parts.document,
                      overflow: TextOverflow.ellipsis,
                      maxLines: 1,
                      style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: palette.textPrimary),
                    ),
                    if (detail.isNotEmpty)
                      Text(
                        detail,
                        overflow: TextOverflow.ellipsis,
                        maxLines: 1,
                        style: TextStyle(fontSize: 11, color: palette.textSecondary),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
