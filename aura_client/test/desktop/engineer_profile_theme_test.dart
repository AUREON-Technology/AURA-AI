// Everything inside the desktop app uses the Engineer theme, the account screens included.
// Profile used to hard-code the legacy dark-indigo `AuraTheme` colours, so it ignored the theme.
import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/auth/presentation/profile_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _SignedIn extends AuthNotifier {
  @override
  Future<UserProfile?> build() async =>
      UserProfile(id: 'u1', email: 'a@example.com', displayName: 'Anas');
}

/// The account cards load from the server; here they fail, which is not what is under test.
class _NoAccount implements AccountClient {
  @override
  dynamic noSuchMethod(Invocation invocation) => throw StateError('no server in this test');
}

/// No identity provider user, so the verify-email banner stays away.
class _NoIdentity implements IdentityService {
  @override
  IdentityUser? get current => null;

  @override
  dynamic noSuchMethod(Invocation invocation) => throw StateError('no identity in this test');
}

Color _textColor(WidgetTester tester, String text) =>
    tester.renderObject<RenderParagraph>(find.text(text)).text.style!.color!;

void main() {
  for (final name in ['light', 'dark']) {
    testWidgets('Profile takes its colours from the $name engineer theme', (tester) async {
      final theme = name == 'light' ? AuraThemeV2.engineerLight : AuraThemeV2.engineerDark;
      final palette = theme.extension<AuraPalette>()!;
      tester.view.physicalSize = const Size(1200, 2400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            authProvider.overrideWith(_SignedIn.new),
            accountClientProvider.overrideWithValue(_NoAccount()),
            accountHasPasswordProvider.overrideWithValue(false),
            identityServiceProvider.overrideWithValue(_NoIdentity()),
          ],
          child: MaterialApp(
            theme: theme,
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            home: const ProfilePage(),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(seconds: 1));
      // The avatar is a network image, which fails in a test; nothing else may.
      final error = tester.takeException();
      expect(error, anyOf(isNull, isA<NetworkImageLoadException>()));

      expect(_textColor(tester, 'Anas'), palette.textPrimary);
      expect(_textColor(tester, 'a@example.com'), palette.textSecondary);
      expect(
        tester.widget<Scaffold>(find.byType(Scaffold).first).backgroundColor ??
            theme.scaffoldBackgroundColor,
        palette.background,
      );
    });
  }
}
