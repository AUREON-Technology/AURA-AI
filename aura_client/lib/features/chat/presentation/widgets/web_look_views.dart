import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../../data/web_look.dart';
import 'step_messages.dart' show stepSeconds;

/// The one notice of a reply whose pages did not open, above the answer: what the answer rests on
/// instead. It stands for the same line the server put at the top of the text.
class WebNotOpenedCard extends StatelessWidget {
  const WebNotOpenedCard({super.key, required this.look});

  final WebLook look;

  static bool showsFor(WebLook? look) => look != null && look.nothingOpened && look.notice != null;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final searched = look.searches > 0;
    return Container(
      key: const Key('web-not-opened'),
      width: double.infinity,
      padding: const EdgeInsets.all(AuraSpacing.md),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        border: Border.all(color: palette.warning.withValues(alpha: 0.5)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.info_outline, size: 18, color: palette.warning),
          const SizedBox(width: AuraSpacing.sm),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  searched ? l10n.chatWebNoneOpenedTitle : l10n.chatWebPageNotOpenedTitle,
                  style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600, color: palette.textPrimary),
                ),
                const SizedBox(height: 2),
                Text(
                  searched ? l10n.chatWebNoneOpenedBody : l10n.chatWebPageNotOpenedBody,
                  style: TextStyle(fontSize: 13, height: 1.4, color: palette.textSecondary),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// How a page read ended, in a few words: "opened · 0.8 s", "didn't allow it".
String webPageEnding(AppLocalizations l10n, WebPageRead page) => switch (page.status) {
      'opened' when page.elapsedMs != null => l10n.chatWebPageOpenedIn(stepSeconds(page.elapsedMs!)),
      'opened' => l10n.chatWebPageOpened,
      'refused' => l10n.chatWebPageRefused,
      'missing' => l10n.chatWebPageMissing,
      'timeout' => l10n.chatWebPageTimeout,
      _ => l10n.chatWebPageFailed,
    };

/// One page in the opened steps: its site and how the read ended. A page that did not open is a fact
/// about that site, not a fault, so it is not red.
class WebPageRow extends StatelessWidget {
  const WebPageRow({super.key, required this.page});

  final WebPageRead page;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
      child: Row(
        children: [
          Icon(
            page.opened ? Icons.check_circle : Icons.remove_circle_outline,
            size: 16,
            color: page.opened ? palette.success : palette.textSecondary,
          ),
          const SizedBox(width: AuraSpacing.sm),
          Expanded(
            child: Align(
              alignment: AlignmentDirectional.centerStart,
              child: Text(
                page.name,
                textDirection: TextDirection.ltr,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 13, color: palette.textPrimary),
              ),
            ),
          ),
          const SizedBox(width: AuraSpacing.sm),
          Text(
            webPageEnding(context.l10n, page),
            style: TextStyle(fontSize: 12, color: palette.textSecondary),
          ),
        ],
      ),
    );
  }
}

/// Under the sources of an answer that read some pages and not others: one quiet line that opens the
/// list of pages.
class WebShutLine extends StatelessWidget {
  const WebShutLine({super.key, required this.look});

  final WebLook look;

  static bool showsFor(WebLook? look) => look != null && look.opened > 0 && look.shut.isNotEmpty;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final shut = look.shut;
    final text = shut.every((p) => p.refused)
        ? l10n.chatWebSitesRefused({for (final p in shut) p.name}.length)
        : l10n.chatWebPagesNotOpened(shut.length);
    return Semantics(
      button: true,
      child: InkWell(
        key: const Key('web-shut-line'),
        borderRadius: BorderRadius.circular(AuraRadius.sm),
        onTap: () => showWebPages(context, look),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.info_outline, size: 14, color: palette.textSecondary),
              const SizedBox(width: 6),
              Flexible(child: Text(text, style: TextStyle(fontSize: 12.5, color: palette.textSecondary))),
              Icon(Icons.expand_more, size: 16, color: palette.textSecondary),
            ],
          ),
        ),
      ),
    );
  }
}

/// Every page the turn tried, in a sheet.
Future<void> showWebPages(BuildContext context, WebLook look) => showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (sheet) => SafeArea(
        child: SingleChildScrollView(
          key: const Key('web-pages-sheet'),
          padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                sheet.l10n.chatWebPagesTitle,
                style: TextStyle(
                    fontSize: 18, fontWeight: FontWeight.w600, color: AuraPalette.of(sheet).textPrimary),
              ),
              const SizedBox(height: AuraSpacing.md),
              for (final page in look.pages) WebPageRow(page: page),
            ],
          ),
        ),
      ),
    );
