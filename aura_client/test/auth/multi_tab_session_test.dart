/// Browser tabs of the web app share localStorage, IndexedDB and the Firebase user, but not
/// memory (audit W-02, W-03, W-08, W-21). Two tabs are two [TokenManager]s over one fake store,
/// one [TabHub] (the Web Locks and BroadcastChannel stand-in) and one fake server that treats a
/// rotated token presented with a different retry key as a replay and revokes the family -- the
/// behaviour of `aura_backend/services/jwt_auth.py`, which is intentional and not weakened.
library;

import 'dart:async';
import 'dart:convert';

import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/auth/refresh_token_store.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/platform/tab_coordinator.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart' show activeConversationIdProvider;
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/engineering/data/agent_task_outbox.dart';
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _SharedStore implements RefreshTokenStore, RefreshRetryKeyStore, RefreshTokenOwnerStore {
  _SharedStore({this.token, this.owner});
  String? token;
  String? owner;
  UnansweredRefresh? unanswered;

  @override
  Future<String?> read() async => token;
  @override
  Future<void> write(String value) async => token = value;
  @override
  Future<void> delete() async => token = null;
  @override
  Future<UnansweredRefresh?> readUnanswered() async => unanswered;
  @override
  Future<void> writeUnanswered(UnansweredRefresh pending) async => unanswered = pending;
  @override
  Future<void> deleteUnanswered() async => unanswered = null;
  @override
  Future<String?> readOwner() async => owner;
  @override
  Future<void> writeOwner(String uid) async => owner = uid;
  @override
  Future<void> deleteOwner() async => owner = null;
}

/// The backend's refresh rules, reduced: a token is accepted once; presented again it is accepted
/// only with the retry key of the request that spent it; anything else revokes the family.
class _Server {
  var _counter = 1;
  String valid = 'r1';
  final _spent = <String, ({String key, String successor})>{};
  bool familyRevoked = false;
  int refreshCalls = 0;
  final refreshKeys = <String>[];
  final revoked = <String>[];

  /// The next /refresh is processed (the token rotates) but its answer never arrives.
  bool loseNextAnswer = false;

  String _issue(String refresh) => jsonEncode(
      {'access_token': 'access-for-$refresh', 'refresh_token': refresh, 'expires_in': 900});

  Future<http.Response> handle(http.Request request) async {
    final path = request.url.path;
    if (path.endsWith('/refresh')) {
      refreshCalls++;
      final body = jsonDecode(request.body) as Map<String, dynamic>;
      final token = body['refresh_token'] as String;
      final key = body['retry_key'] as String;
      refreshKeys.add(key);
      if (familyRevoked) return http.Response('{"detail":"revoked"}', 401);
      if (token == valid) {
        final successor = 'r${++_counter}';
        _spent[token] = (key: key, successor: successor);
        valid = successor;
        if (loseNextAnswer) {
          loseNextAnswer = false;
          throw http.ClientException('answer lost', request.url);
        }
        return http.Response(_issue(successor), 200);
      }
      final spent = _spent[token];
      if (spent != null && spent.key == key) return http.Response(_issue(spent.successor), 200);
      familyRevoked = true; // a replay
      return http.Response('{"detail":"refresh token replayed"}', 401);
    }
    if (path.endsWith('/revoke')) {
      revoked.add((jsonDecode(request.body) as Map<String, dynamic>)['refresh_token'] as String);
      return http.Response('{}', 200);
    }
    // /token: a new family for the account that just signed in.
    final successor = 'r${++_counter}';
    valid = successor;
    return http.Response(_issue(successor), 200);
  }
}

class _LocalBackend extends BackendUrlNotifier {
  @override
  String build() => 'http://127.0.0.1:8000';
}

/// A tab showing [userId]. Registers for what other tabs announce, as the app's notifier does.
class _Shown extends AuthNotifier {
  _Shown(this.userId);
  final String userId;
  int endedFromOtherTab = 0;

  @override
  Future<UserProfile?> build() async {
    watchOtherTabs();
    return UserProfile(id: userId, email: '$userId@example.com', displayName: userId);
  }

  @override
  Future<String?> getIdToken() async => null;

  @override
  Future<void> endSessionFromOtherTab() async {
    endedFromOtherTab++;
    await super.endSessionFromOtherTab();
  }
}

class _Identity implements IdentityService {
  @override
  dynamic noSuchMethod(Invocation invocation) => null;
  @override
  Future<void> signOut() async {}
}

class _Db extends AppDatabase {
  _Db() : super.forTesting(NativeDatabase.memory());
  bool failWipe = false;
  int wipes = 0;
  @override
  Future<void> wipeUserData() async {
    if (failWipe) throw StateError('the database worker is unavailable');
    wipes++;
  }
}

class _Tab {
  _Tab(this.container, this.hubTab, this.tokens, this.requests);
  final ProviderContainer container;
  final HubTab hubTab;
  final TokenManager tokens;
  final List<http.Request> requests;
  AuthNotifier get auth => container.read(authProvider.notifier);
  UserProfile? get shown => container.read(authProvider).value;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late TabHub hub;
  late _Server server;
  late _SharedStore store;

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    SharedPreferences.setMockInitialValues({});
    hub = TabHub();
    server = _Server();
    store = _SharedStore(token: 'r1', owner: 'user-1');
  });

  Future<_Tab> openTab({
    String user = 'user-1',
    bool realAuth = true,
    _Db? db,
    TabCoordinator? coordinator,
    Future<void>? gate,
  }) async {
    final requests = <http.Request>[];
    final hubTab = coordinator is HubTab ? coordinator : hub.tab();
    final client = MockClient((request) async {
      requests.add(request);
      if (gate != null) await gate;
      return server.handle(request);
    });
    final container = ProviderContainer(retry: (_, _) => null, overrides: [
      backendUrlProvider.overrideWith(_LocalBackend.new),
      identityServiceProvider.overrideWithValue(_Identity()),
      tabCoordinatorProvider.overrideWithValue(hubTab),
      if (db != null) databaseProvider.overrideWith((ref) {
        ref.onDispose(db.close);
        return db;
      }),
      authProvider.overrideWith(() => _Shown(user)),
      tokenManagerProvider.overrideWith((ref) {
        final tokens = TokenManager(
          ref,
          httpClient: client,
          store: store,
          tabs: hubTab,
          attestationHeaders: (_) async => {},
        )..sharedAcrossTabsOverride = true;
        ref.onDispose(tokens.dispose);
        return tokens;
      }),
    ]);
    addTearDown(container.dispose);
    await container.read(authProvider.future);
    return _Tab(container, hubTab, container.read(tokenManagerProvider), requests);
  }

  group('W-02: two tabs refreshing at once', () {
    test('exactly one /refresh: the second tab adopts the winner\'s tokens, nothing looks like a replay',
        () async {
      final a = await openTab();
      final b = await openTab();

      final results = await Future.wait([a.tokens.getValidAccessToken(), b.tokens.getValidAccessToken()]);

      expect(results, ['access-for-r2', 'access-for-r2']);
      expect(server.refreshCalls, 1);
      expect(server.familyRevoked, isFalse);
      expect(store.token, 'r2');
    });

    test('when the winner\'s message does not arrive, the loser re-reads storage and rotates in turn -- never a replay',
        () async {
      final a = await openTab();
      final b = await openTab();
      b.hubTab.open = false; // b hears nothing

      final results = await Future.wait([a.tokens.getValidAccessToken(), b.tokens.getValidAccessToken()]);

      expect(results.toSet(), {'access-for-r2', 'access-for-r3'});
      expect(server.refreshCalls, 2);
      expect(server.familyRevoked, isFalse, reason: 'b presented r2, the stored token, not its stale r1');
      expect(store.token, 'r3');
    });

    test('without the lock the same race IS a replay (the fake server really detects it)', () async {
      // Two managers that share nothing but the store: both read r1, both send it.
      final a = await openTab(coordinator: TabHub().tab());
      final b = await openTab(coordinator: TabHub().tab());

      await Future.wait([a.tokens.getValidAccessToken(), b.tokens.getValidAccessToken()]);

      expect(server.familyRevoked, isTrue);
    });

    test('a refresh another tab sent without an answer is retried by this tab with the SAME key', () async {
      final a = await openTab();
      final b = await openTab();
      server.loseNextAnswer = true;

      expect(await a.tokens.getValidAccessToken(), isNull, reason: 'no answer, no exchange token');
      expect(store.unanswered, isNotNull, reason: 'persisted before the request left (INT-105)');

      final token = await b.tokens.getValidAccessToken();

      expect(token, 'access-for-r2');
      expect(server.refreshKeys, hasLength(2));
      expect(server.refreshKeys[1], server.refreshKeys[0]);
      expect(server.familyRevoked, isFalse);
    });
  });

  group('W-03: sign-out and account changes reach the other tabs', () {
    test('a sign-out in one tab ends the session in the other, which touches nothing shared', () async {
      final a = await openTab();
      final b = await openTab();
      final generationBefore = a.tokens.sessionGeneration;
      a.container.read(activeConversationIdProvider.notifier).setSession('open');

      await b.tokens.clear(revoke: true);
      await Future<void>.delayed(Duration.zero);

      expect(a.shown, isNull);
      expect(a.container.read(activeConversationIdProvider), isNot('open'), reason: 'nor the old account\'s chat');
      expect((a.container.read(authProvider.notifier) as _Shown).endedFromOtherTab, 1);
      expect(a.container.read(sessionExpiredProvider), isTrue);
      expect(a.tokens.sessionGeneration, isNot(generationBefore), reason: 'in-flight answers are dropped');
      expect(a.requests, isEmpty, reason: 'a revokes nothing and refreshes nothing');
      expect(server.revoked, ['r1'], reason: 'only b revoked, once');
    });

    test('b signing in as another account ends a, and a never revokes or reuses b\'s token', () async {
      final a = await openTab(user: 'user-1');
      final b = await openTab(user: 'user-2');
      server.valid = 'r1';

      final outcome = await b.tokens.startSession('firebase-token-of-user-2', ownerUid: 'user-2');
      await Future<void>.delayed(Duration.zero);

      expect(outcome, SessionStart.started);
      expect(a.shown, isNull);
      expect(a.requests, isEmpty);
      expect(store.owner, 'user-2');
      expect(store.token, isNot('r1'));
      expect(server.revoked, ['r1'], reason: 'b revoked the previous session, a did nothing');
    });

    test('the same account signing in in another tab leaves this tab signed in', () async {
      final a = await openTab(user: 'user-1');
      final b = await openTab(user: 'user-1');

      await b.tokens.startSession('firebase-token-of-user-1', ownerUid: 'user-1');
      await Future<void>.delayed(Duration.zero);

      expect(a.shown?.id, 'user-1');
    });

    test('a tab refuses to adopt a refresh token stored for another account and ends its session', () async {
      store = _SharedStore(token: 'r9', owner: 'user-2');
      final a = await openTab(user: 'user-1');

      final token = await a.tokens.getValidAccessToken();

      expect(token, isNull);
      expect(a.requests, isEmpty, reason: 'no /refresh with user-2\'s token, no exchange as user-2');
      expect(a.shown, isNull);
      expect(store.token, 'r9', reason: 'user-2\'s session is left exactly as it is');
    });

    test('a token stored without an owner (older sign-in) is still adopted', () async {
      store = _SharedStore(token: 'r1');
      final a = await openTab();

      expect(await a.tokens.getValidAccessToken(), 'access-for-r2');
    });

    test('a refresh answered after another tab started a new session does not overwrite it', () async {
      final gate = Completer<void>();
      final a = await openTab(user: 'user-1', gate: gate.future);

      final pending = a.tokens.getValidAccessToken();
      await Future<void>.delayed(const Duration(milliseconds: 10));
      store.token = 'r-other-account'; // another tab signed in as someone else meanwhile
      store.owner = 'user-2';
      gate.complete();
      await pending;

      expect(store.token, 'r-other-account');
      expect(store.owner, 'user-2');
      expect(server.revoked, contains('r2'), reason: 'the answer for the stale session was revoked, not stored');
    });

    test('a tab that was hidden compares its account with storage when it is shown again', () async {
      final a = await openTab(user: 'user-1');
      const secure = FlutterSecureStorage();

      await secure.write(key: 'user_id', value: 'user-1');
      a.hubTab.show();
      await Future<void>.delayed(Duration.zero);
      expect(a.shown?.id, 'user-1', reason: 'storage agrees with the tab');

      await secure.deleteAll(); // another tab signed out and wiped
      a.hubTab.show();
      await Future<void>.delayed(Duration.zero);
      expect(a.shown, isNull);
    });

    test('a different account in storage ends the tab on focus too', () async {
      final a = await openTab(user: 'user-1');
      await const FlutterSecureStorage().write(key: 'user_id', value: 'user-2');

      a.hubTab.show();
      await Future<void>.delayed(Duration.zero);

      expect(a.shown, isNull);
    });
  });

  group('W-08: a failed sign-out still ends signed out', () {
    test('a throwing database wipe: credentials cleared, login state reached, marker left, notice raised',
        () async {
      final db = _Db()..failWipe = true;
      final a = await openTab(db: db);
      await const FlutterSecureStorage().write(key: 'user_id', value: 'user-1');
      await const FlutterSecureStorage().write(key: 'auth_token', value: 'google-token');

      await a.auth.signOut();

      expect(a.shown, isNull);
      expect(a.container.read(authProvider).isLoading, isFalse);
      expect(store.token, isNull, reason: 'refresh token removed');
      expect(await const FlutterSecureStorage().read(key: 'auth_token'), isNull);
      expect(await const FlutterSecureStorage().read(key: 'user_id'), isNull);
      expect(await const FlutterSecureStorage().read(key: 'pending_local_data_wipe'), '1');
      expect(a.container.read(signOutWipeFailedProvider), isTrue);
    });

    test('the next sign-in wipes what the failed sign-out left, even though user_id is gone', () async {
      final db = _Db()..failWipe = true;
      final a = await openTab(db: db);
      await a.auth.signOut();
      expect(db.wipes, 0);

      db.failWipe = false;
      await a.auth.signInMock('Ann', 'ann@example.com');

      expect(db.wipes, 1);
      expect(await const FlutterSecureStorage().read(key: 'pending_local_data_wipe'), isNull);
      expect(a.container.read(signOutWipeFailedProvider), isFalse);
    });

    test('a working sign-out raises no notice and leaves no marker', () async {
      final db = _Db();
      final a = await openTab(db: db);
      a.container.read(activeConversationIdProvider.notifier).setSession('open');

      await a.auth.signOut();

      expect(a.shown, isNull);
      expect(a.container.read(activeConversationIdProvider), isNot('open'), reason: 'the next sign-in opens a new chat');
      expect(db.wipes, 1);
      expect(a.container.read(signOutWipeFailedProvider), isFalse);
      expect(await const FlutterSecureStorage().read(key: 'pending_local_data_wipe'), isNull);
    });
  });

  group('W-21: the queued Engineer tasks of two tabs', () {
    Future<(ProviderContainer, AgentTaskOutbox)> outboxTab(String name, HubTab tab) async {
      final c = ProviderContainer(retry: (_, _) => null, overrides: [
        authProvider.overrideWith(() => _Shown('user-1')),
        tabCoordinatorProvider.overrideWithValue(tab),
      ]);
      addTearDown(c.dispose);
      await c.read(authProvider.future);
      c.read(agentTaskOutboxProvider);
      final outbox = c.read(agentTaskOutboxProvider.notifier);
      await outbox.ready;
      return (c, outbox);
    }

    Future<List<String>> savedGoals() async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      final raw = prefs.getString('aura.agent_task_outbox.v1');
      if (raw == null) return const [];
      return [for (final e in jsonDecode(raw) as List) (e as Map)['goal'] as String];
    }

    // The gateway is unreachable, so queued tasks stay queued: auraApiClientProvider is not
    // overridden and the default client fails; the entries are saved before the first attempt.
    test('both tabs\' queued tasks survive each other\'s writes', () async {
      final (_, a) = await outboxTab('a', hub.tab());
      final (_, b) = await outboxTab('b', hub.tab()); // restored an empty queue, like a tab opened earlier

      await a.enqueue('goal from tab A');
      await b.enqueue('goal from tab B'); // writes its own memory: must not drop A's

      expect(await savedGoals(), containsAll(['goal from tab A', 'goal from tab B']));
    });

    test('a task one tab settles is removed from the saved queue, the other tab\'s stays', () async {
      final (_, a) = await outboxTab('a', hub.tab());
      final (_, b) = await outboxTab('b', hub.tab());
      final fromA = await a.enqueue('goal from tab A');
      await b.enqueue('goal from tab B');

      await a.dismiss(fromA!.clientRequestId);

      expect(await savedGoals(), ['goal from tab B']);
    });

    test('ending the session in another tab drops only this tab\'s memory, not the saved queue', () async {
      final (c, a) = await outboxTab('a', hub.tab());
      await a.enqueue('goal from tab A');

      a.releaseInMemory();

      expect(c.read(agentTaskOutboxProvider).entries, isEmpty);
      expect(await savedGoals(), ['goal from tab A']);
    });
  });
}
