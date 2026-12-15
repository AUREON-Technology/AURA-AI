import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../core/config/legal_links.dart';
import '../../../core/design_system/design_system.dart';
import '../../../l10n/l10n.dart';

final legalLinksProvider = Provider<LegalLinks>((ref) => LegalLinks.fromEnvironment());

/// Opens a legal page in the browser. A provider so a test can see what would open without
/// leaving the app (as `paymentPageLauncherProvider` does for checkout).
final legalPageLauncherProvider = Provider<Future<bool> Function(Uri)>(
  (ref) => (uri) => launchUrl(uri, mode: LaunchMode.externalApplication),
);

/// Opens [uri] with [open], and says so when the browser could not.
Future<void> openLegalPage(BuildContext context, Future<bool> Function(Uri) open, Uri uri) async {
  var opened = false;
  try {
    opened = await open(uri);
  } catch (_) {
    opened = false;
  }
  if (!opened && context.mounted) {
    AuraSnackbar.show(context, message: context.l10n.legalLinkOpenFailed, kind: AuraSnackbarKind.error);
  }
}

/// "By continuing you agree to the Terms of Service · Privacy Policy" at sign-up, linking only
/// the pages this build was given.
class LegalLinksText extends ConsumerWidget {
  const LegalLinksText({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final links = ref.watch(legalLinksProvider);
    if (links.isEmpty) return const SizedBox.shrink();
    final open = ref.read(legalPageLauncherProvider);
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final style = TextStyle(color: palette.textSecondary, fontSize: 12);
    Widget link(String label, Uri uri) => TextButton(
          key: Key('legal-$label'),
          style: TextButton.styleFrom(padding: const EdgeInsets.symmetric(horizontal: 4), minimumSize: Size.zero),
          onPressed: () => openLegalPage(context, open, uri),
          child: Text(label, style: style.copyWith(decoration: TextDecoration.underline)),
        );
    return Wrap(
      key: const Key('legal-links'),
      alignment: WrapAlignment.center,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        Text(l10n.legalAgreePrefix, style: style),
        if (links.terms != null) link(l10n.legalTerms, links.terms!),
        if (links.privacy != null) link(l10n.legalPrivacy, links.privacy!),
        if (links.refund != null) link(l10n.legalRefund, links.refund!),
      ],
    );
  }
}
