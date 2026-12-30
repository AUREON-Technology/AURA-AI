import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/core/routing/side_menu.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart';
import 'package:aura_client/features/settings/presentation/settings_rows.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'auth_provider.dart';
import 'verify_email_banner.dart';

class ProfilePage extends ConsumerWidget {
  const ProfilePage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final authState = ref.watch(authProvider);
    final palette = AuraPalette.of(context);

    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        title: Text(
          context.l10n.profileTitle,
          style: TextStyle(fontWeight: FontWeight.bold, color: palette.textPrimary),
        ),
      ),
      body: authState.when(
        data: (profile) {
          if (profile == null) {
            return Center(child: Text(context.l10n.profileNotSignedIn, style: TextStyle(color: palette.textSecondary)));
          }

          // The margin is inside the scroll view, so the cards scroll to the edges of the screen
          // instead of being cut off short of them.
          return SingleChildScrollView(
            padding: const EdgeInsets.all(24.0),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _ProfileHeader(profile: profile),
                const SizedBox(height: 24),
                const VerifyEmailBanner(),
                // Audit C7: the details and password this server keeps (`/api/v3/me`).
                const AccountDetailsCard(),
                // These apps sign in through the browser, so there is no password to change here:
                // the row leads to the page that says so and opens the web app.
                if (isDesktopIde) ...[
                  const SizedBox(height: 24),
                  Card(
                    clipBehavior: Clip.antiAlias,
                    child: AuraListTile(
                      key: const Key('profile-sign-in-methods'),
                      icon: Icons.key_outlined,
                      title: context.l10n.profileSignInMethods,
                      subtitle: context.l10n.accountOnWebTitle,
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => context.push('/sign-in-methods'),
                    ),
                  ),
                ],
                const SizedBox(height: 24),
                const AccountDataCard(),
                const SizedBox(height: 24),
                const SettingsSignOutButton(),
              ],
            ),
          );
        },
        loading: () => Center(child: CircularProgressIndicator(color: palette.brand)),
        error: (err, _) => Center(
          child: SingleChildScrollView(
            child: AuraFailureView(failure: AuraFailure.from(err)),
          ),
        ),
      ),
    );
  }
}

class _ProfileHeader extends StatelessWidget {
  const _ProfileHeader({required this.profile});

  final UserProfile profile;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(24.0),
        child: Column(
          children: [
            ProfileInitialAvatar(name: profile.displayName, photoUrl: profile.photoUrl, radius: 46),
            const SizedBox(height: 18),
            Text(
              profile.displayName,
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold, color: palette.textPrimary),
            ),
            const SizedBox(height: 4),
            Text(
              profile.email,
              textAlign: TextAlign.center,
              style: TextStyle(color: palette.textSecondary, fontSize: 13),
            ),
          ],
        ),
      ),
    );
  }
}
