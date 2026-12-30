import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../core/config/app_links.dart';
import '../../../core/design_system/design_system.dart';
import '../../../l10n/l10n.dart';

/// What the sign-in methods and two-step pages show in the Windows and Linux apps. Both manage the
/// Firebase user, which those apps never have: they sign in through the browser.
class AccountOnWebNotice extends ConsumerWidget {
  const AccountOnWebNotice({super.key, required this.title, required this.path});

  final String title;

  /// The same page in the web app, which routes by hash.
  final String path;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final base = ref.watch(appBaseUrlProvider);
    return Scaffold(
      appBar: AppBar(title: Text(title)),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: AuraEmptyState(
            key: const Key('account-on-web'),
            icon: Icons.open_in_browser,
            title: l10n.accountOnWebTitle,
            message: l10n.accountOnWebMessage,
            actionLabel: base.isEmpty ? null : l10n.accountOnWebOpen,
            onAction: base.isEmpty ? null : () => launchUrl(Uri.parse('$base/#$path')),
          ),
        ),
      ),
    );
  }
}
