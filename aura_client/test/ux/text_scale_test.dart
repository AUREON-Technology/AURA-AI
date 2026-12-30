/// A11Y-004 / UI-017: the principal screens must neither overflow nor clip at the largest text
/// scale a phone offers (2.0) on a 320 px wide screen, in English and in Arabic (longer copy,
/// right-to-left). Flutter reports a RenderFlex overflow as a framework exception, which
/// `tester.takeException()` returns -- so "no exception" is "no overflow".
///
/// What this cannot settle headless: how each platform's own font fallback and the system's
/// font-size setting render; it checks layout, not glyphs.
library;

import 'dart:async';

import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/features/notifications/notification_center.dart' show unreadNotificationCountProvider;
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/auth/presentation/login_page.dart';
import 'package:aura_client/features/chat/presentation/widgets/empty_state_chat.dart';
import 'package:aura_client/features/settings/presentation/settings_page.dart';
import 'package:aura_client/features/settings/presentation/settings_group_page.dart';
import 'package:aura_client/features/settings/presentation/settings_groups.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/no_identity.dart';

class _SignedOut extends AuthNotifier {
  @override
  FutureOr<UserProfile?> build() => null;
}

Widget _app(Locale locale, Widget home) => MaterialApp(
      theme: AuraThemeV2.light,
      locale: locale,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context).copyWith(textScaler: const TextScaler.linear(2.0)),
        child: child!,
      ),
      home: home,
    );

void _narrow(WidgetTester tester) {
  tester.view.physicalSize = const Size(320, 640);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
}

/// Drains every framework exception, so one failing screen reports all of its overflows.
List<String> _exceptions(WidgetTester tester) {
  final found = <String>[];
  Object? e;
  while ((e = tester.takeException()) != null) {
    found.add(e.toString().split('\n').first);
  }
  return found;
}

void main() {
  setUpAll(EncryptionService.init);

  for (final locale in const [Locale('en'), Locale('ar')]) {
    group('text scale 2.0 at 320 px, ${locale.languageCode}', () {
      testWidgets('sign-in', (tester) async {
        _narrow(tester);
        await tester.pumpWidget(ProviderScope(
          overrides: [authProvider.overrideWith(_SignedOut.new)],
          child: _app(locale, const LoginPage()),
        ));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 100));
        expect(_exceptions(tester), isEmpty);
      });

      testWidgets('Copilot empty state', (tester) async {
        _narrow(tester);
        final db = AppDatabase.forTesting(NativeDatabase.memory());
        addTearDown(db.close);
        await tester.pumpWidget(ProviderScope(
          overrides: [databaseProvider.overrideWithValue(db)],
          child: _app(locale, Scaffold(body: EmptyStateChat(onSuggestionSelected: (_) {}))),
        ));
        await tester.pump();
        expect(_exceptions(tester), isEmpty);
      });

      testWidgets('You hub', (tester) async {
        _narrow(tester);
        await tester.pumpWidget(ProviderScope(overrides: [unreadNotificationCountProvider.overrideWithValue(0)], child: _app(locale, const SettingsPage())));
        await tester.pump();
        expect(_exceptions(tester), isEmpty);
      });

      testWidgets('Settings group pages', (tester) async {
        _narrow(tester);
        for (final group in SettingsGroup.values) {
          await tester.pumpWidget(ProviderScope(
            overrides: [
              unreadNotificationCountProvider.overrideWithValue(0),
              identityServiceProvider.overrideWithValue(NoIdentity()),
            ],
            child: _app(locale, SettingsGroupPage(group: group)),
          ));
          await tester.pump();
          expect(_exceptions(tester), isEmpty, reason: group.name);
          await tester.pumpWidget(const SizedBox());
        }
      });
    });
  }
}
