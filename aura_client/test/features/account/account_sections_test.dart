// Audit C7: the person's own account on this server -- profile and password, model preferences,
// usage -- driven against a fake AccountClient (the parsing is covered against plain maps below).
import 'dart:convert';
import 'dart:typed_data';

import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/account/password_reauth.dart';
import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _FakeAccount implements AccountClient {
  AccountProfile current = const AccountProfile(
    id: 'u1', displayName: 'Anas', language: 'en', role: 'User', email: 'a@example.com', timezone: 'UTC',
  );
  final List<Map<String, String?>> patches = [];
  final List<ModelPreferences> saved = [];
  int resets = 0;
  Object? passwordError;
  ({String password, String token})? passwordCall;
  ModelSettingsView settings = const ModelSettingsView(
    settings: ModelPreferences(temperature: 0.4),
    effective: ModelPreferences(routingPolicy: 'balanced', requireLocal: false, temperature: 0.4),
    routingPolicies: ['local_first', 'cheapest', 'fastest', 'quality_first', 'balanced'],
    models: [
      CatalogModel(id: 'hosted1', model: 'llama-3.3-70b', local: false, available: true, thirdParty: true),
      CatalogModel(id: 'ollama', model: 'qwen2.5:3b', local: true, available: false),
    ],
  );
  AccountUsage usageValue = AccountUsage.fromJson(
    {
      'metered': true,
      'period': '2026-12',
      'resets_at': '2027-01-01T00:00:00+00:00',
      'plan': {'id': 'free'},
      'messages': {'used': 40, 'allowed': 100},
      'storage': {'used_bytes': 3 << 20, 'allowed_bytes': 1 << 30},
      'tokens': {'available': true, 'turns': 12, 'total_tokens': 3456},
      'plan_tokens': {'used': 150000, 'allowed': 200000},
    },
    {
      'messages': [
        {'period': '2026-12', 'messages_used': 40},
        {'period': '2026-11', 'messages_used': 75},
      ],
    },
  );

  @override
  Future<AccountProfile> profile() async => current;

  @override
  Future<AccountProfile> updateProfile({String? displayName, String? language, String? timezone}) async {
    patches.add({'display_name': displayName, 'language': language, 'timezone': timezone});
    if (timezone == 'Mars/Base') {
      throw const AuraApiError(error: 'invalid_field', message: 'invalid_field', retryable: false, statusCode: 422);
    }
    current = AccountProfile(
      id: current.id,
      displayName: displayName ?? current.displayName,
      language: language ?? current.language,
      timezone: timezone ?? current.timezone,
      role: current.role,
    );
    return current;
  }

  @override
  Future<PasswordChangeResult> changePassword({required String newPassword, required String freshIdToken}) async {
    passwordCall = (password: newPassword, token: freshIdToken);
    if (passwordError != null) throw passwordError!;
    return const PasswordChangeResult(revocationIncomplete: false);
  }

  @override
  Future<ModelSettingsView> modelSettings() async => settings;

  @override
  Future<void> saveModelSettings(ModelPreferences preferences) async => saved.add(preferences);

  @override
  Future<void> resetModelSettings() async => resets++;

  @override
  Future<AccountUsage> usage() async => usageValue;

  Object? exportError;
  int exports = 0;

  @override
  Future<({String fileName, Uint8List bytes})> exportMyData() async {
    exports++;
    if (exportError != null) throw exportError!;
    return (fileName: 'aura-data-2026-12-01.json', bytes: Uint8List.fromList(utf8.encode('{"version": 1}')));
  }
}

class _SignedIn extends AuthNotifier {
  int signOuts = 0;

  @override
  Future<UserProfile?> build() async => UserProfile(id: 'u1', email: 'a@example.com', displayName: 'Anas');

  @override
  Future<void> signOut() async => signOuts++;
}

Future<void> _pump(
  WidgetTester tester,
  Widget child, {
  required _FakeAccount account,
  _SignedIn? auth,
  bool hasPassword = true,
  FreshPasswordToken? reauth,
  SaveDownload? save,
}) async {
  tester.view.physicalSize = const Size(1200, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        accountClientProvider.overrideWithValue(account),
        accountHasPasswordProvider.overrideWithValue(hasPassword),
        authProvider.overrideWith(() => auth ?? _SignedIn()),
        freshPasswordTokenProvider.overrideWithValue(reauth ?? (_) async => 'fresh-token'),
        saveDownloadProvider.overrideWithValue(save ?? ({required fileName, required bytes, dialogTitle}) async => true),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: SingleChildScrollView(child: child)),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

Future<void> _openPasswordDialog(WidgetTester tester, String current, String next, String confirm) async {
  await tester.tap(find.byKey(const Key('account-change-password')));
  await tester.pumpAndSettle();
  await tester.enterText(find.descendant(of: find.byKey(const Key('password-current')), matching: find.byType(TextField)), current);
  await tester.enterText(find.descendant(of: find.byKey(const Key('password-new')), matching: find.byType(TextField)), next);
  await tester.enterText(find.descendant(of: find.byKey(const Key('password-confirm')), matching: find.byType(TextField)), confirm);
  await tester.pump();
  await tester.tap(find.byKey(const Key('password-submit')));
  await tester.pumpAndSettle();
}

TextField _field(WidgetTester tester, String key) =>
    tester.widget<TextField>(find.descendant(of: find.byKey(Key(key)), matching: find.byType(TextField)));

void main() {
  group('profile', () {
    testWidgets('loads the server profile and saves only what changed', (tester) async {
      final account = _FakeAccount();
      await _pump(tester, const AccountDetailsCard(), account: account);

      expect(_field(tester, 'account-display-name').controller!.text, 'Anas');
      expect(find.text('Role: User'), findsOneWidget);

      await tester.enterText(
          find.descendant(of: find.byKey(const Key('account-display-name')), matching: find.byType(TextField)), 'Anas I.');
      await tester.pump();
      await tester.tap(find.byKey(const Key('account-save')));
      await tester.pumpAndSettle();

      expect(account.patches, [
        {'display_name': 'Anas I.', 'language': null, 'timezone': null},
      ]);
      expect(find.text('Your details are saved.'), findsOneWidget);
    });

    testWidgets('a time zone the server refuses is named on the field', (tester) async {
      final account = _FakeAccount();
      await _pump(tester, const AccountDetailsCard(), account: account);

      await tester.enterText(
          find.descendant(of: find.byKey(const Key('account-timezone')), matching: find.byType(TextField)), 'Mars/Base');
      await tester.pump();
      await tester.tap(find.byKey(const Key('account-save')));
      await tester.pumpAndSettle();

      expect(find.textContaining('not a time zone name'), findsOneWidget);
    });

    testWidgets('an account without a password is not offered a password change', (tester) async {
      await _pump(tester, const AccountDetailsCard(), account: _FakeAccount(), hasPassword: false);
      expect(find.byKey(const Key('account-change-password')), findsNothing);
    });
  });

  group('password', () {
    testWidgets('mismatched or weak new passwords are caught before any call', (tester) async {
      final account = _FakeAccount();
      await _pump(tester, const AccountDetailsCard(), account: account);

      await _openPasswordDialog(tester, 'Old-pass-1234', 'New-pass-1234!', 'Different-1234!');
      expect(find.text('The new passwords do not match.'), findsOneWidget);

      await tester.enterText(find.descendant(of: find.byKey(const Key('password-new')), matching: find.byType(TextField)), 'short');
      await tester.enterText(find.descendant(of: find.byKey(const Key('password-confirm')), matching: find.byType(TextField)), 'short');
      await tester.tap(find.byKey(const Key('password-submit')));
      await tester.pumpAndSettle();
      expect(find.textContaining('too weak'), findsOneWidget);
      expect(account.passwordCall, isNull);
    });

    testWidgets('a wrong current password is said plainly, and nothing is sent', (tester) async {
      final account = _FakeAccount();
      await _pump(
        tester,
        const AccountDetailsCard(),
        account: account,
        reauth: (_) async => throw const IdentityError(IdentityErrorKind.wrongCredentials, 'wrong-password'),
      );

      await _openPasswordDialog(tester, 'nope', 'New-pass-1234!', 'New-pass-1234!');

      expect(find.text('The current password is not right.'), findsOneWidget);
      expect(account.passwordCall, isNull);
    });

    testWidgets("the server's refusals are worded, not shown as slugs", (tester) async {
      final account = _FakeAccount()
        ..passwordError = const AuraApiError(
            error: 'password_not_enabled', message: 'password_not_enabled', retryable: false, statusCode: 409);
      await _pump(tester, const AccountDetailsCard(), account: account);

      await _openPasswordDialog(tester, 'Old-pass-1234', 'New-pass-1234!', 'New-pass-1234!');

      expect(find.textContaining('signs in without a password'), findsOneWidget);
      expect(find.text('password_not_enabled'), findsNothing);
    });

    testWidgets('a change sends the fresh sign-in token and signs this device out', (tester) async {
      final account = _FakeAccount();
      final auth = _SignedIn();
      await _pump(tester, const AccountDetailsCard(), account: account, auth: auth);

      await _openPasswordDialog(tester, 'Old-pass-1234', 'New-pass-1234!', 'New-pass-1234!');

      expect(account.passwordCall, (password: 'New-pass-1234!', token: 'fresh-token'));
      expect(auth.signOuts, 1);
      expect(find.byType(AlertDialog), findsNothing);
    });
  });

  group('model preferences', () {
    testWidgets('lists the models with who runs them, and a policy choice keeps the other fields', (tester) async {
      final account = _FakeAccount();
      await _pump(tester, const ModelPreferencesSection(), account: account);

      expect(find.text('llama-3.3-70b'), findsOneWidget);
      expect(find.textContaining('Hosted by a third party'), findsOneWidget);
      expect(find.textContaining('Self-hosted · Not answering right now'), findsOneWidget);
      expect(find.text('Server default (Balanced)'), findsOneWidget);

      await tester.tap(find.byKey(const Key('model-routing-policy')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Local first').last);
      await tester.pumpAndSettle();

      expect(account.saved, hasLength(1));
      expect(account.saved.single.routingPolicy, 'local_first');
      expect(account.saved.single.temperature, 0.4, reason: 'PUT replaces all fields; an edit keeps the rest');
    });

    testWidgets('require-local cannot be turned on where no local model exists', (tester) async {
      final account = _FakeAccount()
        ..settings = const ModelSettingsView(
          settings: ModelPreferences(),
          effective: ModelPreferences(routingPolicy: 'balanced'),
          routingPolicies: ['balanced'],
          models: [CatalogModel(id: 'hosted1', model: 'm', local: false, available: true)],
        );
      await _pump(tester, const ModelPreferencesSection(), account: account);

      final tile = tester.widget<SwitchListTile>(find.byKey(const Key('model-require-local')));
      expect(tile.onChanged, isNull);
      expect(find.textContaining('No local model is configured'), findsOneWidget);
      expect(find.byKey(const Key('model-reset')), findsNothing, reason: 'nothing stored, nothing to reset');
    });

    testWidgets('reset forgets the stored preferences', (tester) async {
      final account = _FakeAccount();
      await _pump(tester, const ModelPreferencesSection(), account: account);
      await tester.tap(find.byKey(const Key('model-reset')));
      await tester.pumpAndSettle();
      expect(account.resets, 1);
    });
  });

  group('usage', () {
    testWidgets('shows the plan, messages, storage, tokens and history', (tester) async {
      await _pump(tester, const AccountUsageCard(), account: _FakeAccount());

      expect(find.text('Plan: free'), findsOneWidget);
      expect(find.text('Messages: 40 of 100'), findsOneWidget);
      expect(find.text('Storage: 3.0 MB of 1.0 GB'), findsOneWidget);
      expect(find.text('3456 tokens over 12 replies this month'), findsOneWidget);
      expect(find.text('Tokens: 150,000 of 200,000'), findsOneWidget);
      expect(find.text('2026-11'), findsOneWidget);
    });

    testWidgets('shows this hour and today with their refill times and how an hour shares the day',
        (tester) async {
      final account = _FakeAccount()
        ..usageValue = AccountUsage.fromJson({
          'metered': true,
          'period': '2026-12',
          'plan': {'id': 'free'},
          'messages': {'used': 41, 'allowed': 150},
          'tokens': {'available': false},
          'windows': {
            'hour': {
              'period': '2026-12-20T14',
              'resets_at': DateTime(2026, 12, 20, 15).toUtc().toIso8601String(),
              'messages': {'used': 3, 'allowed': 4},
              'tokens': {'used': 11200, 'allowed': 16000},
            },
            'day': {
              'period': '2026-12-20',
              'resets_at': DateTime(2026, 12, 21, 2).toUtc().toIso8601String(),
              'messages': {'used': 6, 'allowed': 10},
              'tokens': {'used': 24000, 'allowed': 40000},
            },
            'month': {
              'period': '2026-12',
              'resets_at': '2027-01-01T00:00:00+00:00',
              'messages': {'used': 41, 'allowed': 150},
              'tokens': {'used': 380000, 'allowed': 600000},
            },
            'hour_share_percent': 40,
          },
        }, {'messages': []});
      await _pump(tester, const AccountUsageCard(), account: account);
      expect(find.byKey(const Key('usage-window-hour')), findsOneWidget);
      expect(find.byKey(const Key('usage-window-day')), findsOneWidget);
      expect(find.text('This hour'), findsOneWidget);
      expect(find.text('Today'), findsOneWidget);
      expect(find.text('Messages: 3 of 4'), findsOneWidget);
      expect(find.text('Messages: 6 of 10'), findsOneWidget);
      expect(find.text('Tokens: 11,200 of 16,000'), findsOneWidget);
      expect(find.text('Refills at 3:00 PM'), findsOneWidget);
      expect(find.byKey(const Key('usage-hour-share-note')), findsOneWidget);
      expect(find.text('This month'), findsOneWidget);
    });

    testWidgets('coding has its own line where the plan counts it apart', (tester) async {
      final account = _FakeAccount()
        ..usageValue = AccountUsage.fromJson({
          'metered': true, 'period': '2026-12', 'plan': {'id': 'pro'}, 'tokens': {'available': false},
          'coding_tokens': {'used': 25000, 'allowed': 500000},
        }, {'messages': []});
      await _pump(tester, const AccountUsageCard(), account: account);
      expect(find.text('Coding tokens: 25,000 of 500,000'), findsOneWidget);
    });

    testWidgets('and none where it shares the chat tokens', (tester) async {
      await _pump(tester, const AccountUsageCard(), account: _FakeAccount());
      expect(find.byKey(const Key('usage-coding-tokens')), findsNothing);
    });

    testWidgets('an older server sends no windows and the card is as before', (tester) async {
      await _pump(tester, const AccountUsageCard(), account: _FakeAccount());
      expect(find.byKey(const Key('usage-window-hour')), findsNothing);
      expect(find.text('This month'), findsNothing);
    });

    testWidgets('an unmetered account is told it has no limits', (tester) async {
      final account = _FakeAccount()
        ..usageValue = AccountUsage.fromJson(
            {'metered': false, 'period': '2026-12', 'tokens': {'available': false}}, {'messages': []});
      await _pump(tester, const AccountUsageCard(), account: account);
      expect(find.text('Your account has no usage limits.'), findsOneWidget);
      expect(find.textContaining('Messages:'), findsNothing);
    });
  });

  group('download my data', () {
    testWidgets('saves the server bundle under the name it suggests', (tester) async {
      final account = _FakeAccount();
      final saved = <String, Uint8List>{};
      await _pump(
        tester,
        const AccountDataCard(),
        account: account,
        save: ({required fileName, required bytes, dialogTitle}) async {
          saved[fileName] = bytes;
          return true;
        },
      );

      await tester.tap(find.byKey(const Key('account-data-download')));
      await tester.pumpAndSettle();

      expect(saved.keys, ['aura-data-2026-12-01.json']);
      expect(utf8.decode(saved.values.single), '{"version": 1}');
      expect(find.text('Saved aura-data-2026-12-01.json.'), findsOneWidget);
    });

    testWidgets('a second download too soon is told to wait, not shown a raw error', (tester) async {
      final account = _FakeAccount()
        ..exportError = const AuraApiError(error: 'rate_limited', message: 'rate_limited', retryable: true, statusCode: 429);
      await _pump(tester, const AccountDataCard(), account: account);

      await tester.tap(find.byKey(const Key('account-data-download')));
      await tester.pumpAndSettle();

      expect(find.textContaining('a moment ago'), findsOneWidget);
    });

    testWidgets('a cancelled save dialog says nothing', (tester) async {
      await _pump(
        tester,
        const AccountDataCard(),
        account: _FakeAccount(),
        save: ({required fileName, required bytes, dialogTitle}) async => false,
      );
      await tester.tap(find.byKey(const Key('account-data-download')));
      await tester.pumpAndSettle();
      expect(find.textContaining('Saved'), findsNothing);
    });
  });

  test('ModelPreferences.toJson sends every field, null meaning no preference', () {
    expect(const ModelPreferences(routingPolicy: 'fastest').toJson(), {
      'routing_policy': 'fastest',
      'require_local': null,
      'temperature': null,
      'max_output_tokens': null,
    });
  });

  test('CatalogModel reads privacy and capabilities from the catalog entry', () {
    final m = CatalogModel.fromJson({
      'id': 'h', 'model': 'x', 'local': false, 'available': true,
      'supports': {'vision': true, 'tools': true},
      'privacy': {'third_party': true, 'max_data_classification': 'internal', 'may_train_on_prompts': true},
    });
    expect(m.thirdParty, isTrue);
    expect(m.mayTrainOnPrompts, isTrue);
    expect(m.maxDataClassification, 'internal');
    expect(m.vision, isTrue);
  });
}
