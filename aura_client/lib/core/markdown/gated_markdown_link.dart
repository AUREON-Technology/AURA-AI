import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';

/// Opens a link outside the app. Replaced in tests so nothing is launched.
@visibleForTesting
Future<bool> Function(Uri uri) markdownLinkLauncher = _launch;

Future<bool> _launch(Uri uri) => launchUrl(uri, mode: LaunchMode.externalApplication);

/// The schemes a link in model output may open. Anything else (`file:`, `javascript:`, an app's
/// own scheme, a relative path) is never opened from an answer.
const Set<String> _openableSchemes = {'http', 'https', 'mailto'};

/// `onTapLink` for every [MarkdownBody] that shows assistant, tool or retrieved content.
///
/// The same reasoning as `gatedMarkdownImage`: a document, e-mail or page can steer an answer into
/// a link whose text says one thing and whose address carries private text to somewhere else. So
/// nothing opens on the tap itself. The person first sees the whole address, and only then opens
/// or copies it.
Future<void> openGatedMarkdownLink(BuildContext context, String text, String? href) async {
  final uri = href == null ? null : Uri.tryParse(href.trim());
  final l10n = context.l10n;
  if (uri == null || !_openableSchemes.contains(uri.scheme.toLowerCase())) {
    AuraSnackbar.show(context, message: l10n.markdownLinkNotOpenable, kind: AuraSnackbarKind.info);
    return;
  }
  final address = uri.toString();
  final choice = await showDialog<_LinkChoice>(
    context: context,
    builder: (dialogContext) => AlertDialog(
      key: const ValueKey('markdown-link-dialog'),
      title: Text(l10n.markdownLinkTitle),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(l10n.markdownLinkBody),
          const SizedBox(height: AuraSpacing.sm),
          LtrContent(
            child: SelectableText(
              address,
              key: const ValueKey('markdown-link-address'),
              style: AuraTypography.code(AuraPalette.of(dialogContext), fontSize: 13),
            ),
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(dialogContext).pop(),
          child: Text(l10n.cancel),
        ),
        TextButton(
          key: const ValueKey('markdown-link-copy'),
          onPressed: () => Navigator.of(dialogContext).pop(_LinkChoice.copy),
          child: Text(l10n.markdownLinkCopy),
        ),
        FilledButton(
          key: const ValueKey('markdown-link-open'),
          onPressed: () => Navigator.of(dialogContext).pop(_LinkChoice.open),
          child: Text(l10n.markdownLinkOpen),
        ),
      ],
    ),
  );
  if (!context.mounted || choice == null) return;
  switch (choice) {
    case _LinkChoice.copy:
      await Clipboard.setData(ClipboardData(text: address));
      if (context.mounted) {
        AuraSnackbar.show(context, message: l10n.commonCopied, kind: AuraSnackbarKind.success);
      }
    case _LinkChoice.open:
      var opened = false;
      try {
        opened = await markdownLinkLauncher(uri);
      } catch (_) {
        opened = false;
      }
      if (!opened && context.mounted) {
        AuraSnackbar.show(context, message: l10n.markdownLinkOpenFailed, kind: AuraSnackbarKind.error);
      }
  }
}

enum _LinkChoice { copy, open }
