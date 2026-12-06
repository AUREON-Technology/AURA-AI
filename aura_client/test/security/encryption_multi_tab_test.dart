/// W-21: two browser tabs share the stored keys but each holds them in its own memory.
library;

import 'dart:io';

import 'package:aura_client/core/platform/tab_coordinator.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:encrypt/encrypt.dart' as encrypt;
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

/// A coordinator whose lock is taken only after another tab has done something: what a tab that
/// waited for the lock finds when it gets it.
class _OtherTabWonFirst extends LocalTabCoordinator {
  _OtherTabWonFirst(this.beforeAction);
  final Future<void> Function() beforeAction;
  final locks = <String>[];

  @override
  Future<T> withLock<T>(String name, Future<T> Function() action) =>
      super.withLock(name, () async {
        locks.add(name);
        await beforeAction();
        return action();
      });
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late Directory support;

  setUp(() {
    support = Directory.systemTemp.createTempSync('aura_keys_');
    addTearDown(() => support.deleteSync(recursive: true));
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('plugins.flutter.io/path_provider'),
      (call) async => support.path,
    );
    FlutterSecureStorage.setMockInitialValues({});
    EncryptionService.debugResetKeyForTesting();
  });

  tearDown(() async {
    tabCoordinatorOverride = null;
    EncryptionService.debugResetKeyForTesting();
    await EncryptionService.init();
  });

  test('first-key generation takes the cross-tab lock and adopts a key another tab stored meanwhile',
      () async {
    final theirs = encrypt.Key.fromSecureRandom(32).base64;
    final coordinator = _OtherTabWonFirst(() async {
      await const FlutterSecureStorage().write(key: 'aura_db_encryption_key', value: theirs);
    });
    tabCoordinatorOverride = coordinator;

    await EncryptionService.init();

    expect(coordinator.locks, contains(EncryptionService.keyLockName));
    expect(await const FlutterSecureStorage().read(key: 'aura_db_encryption_key'), theirs,
        reason: 'not overwritten with a second random key');
    // Sealed with their key: a value this tab writes opens with the stored key.
    final sealed = EncryptionService.encryptText('hello');
    EncryptionService.debugSetKeysForTesting(legacy: encrypt.Key.fromBase64(theirs));
    expect(EncryptionService.decryptText(sealed), 'hello');
  });

  test('with no other tab, the first init generates and stores a key', () async {
    await EncryptionService.init();

    expect(await const FlutterSecureStorage().read(key: 'aura_db_encryption_key'), isNotNull);
    expect(EncryptionService.hasLegacyKey, isTrue);
  });

  test('the legacy key is not retired while another tab is open, and is once it is the only one',
      () async {
    final hub = TabHub();
    final mine = hub.tab();
    final other = hub.tab();
    tabCoordinatorOverride = mine;
    await EncryptionService.init();
    EncryptionService.debugSetKeysForTesting(
      legacy: encrypt.Key.fromSecureRandom(32),
      dataKeys: {'0123abcd': encrypt.Key.fromSecureRandom(32)},
      primaryKid: '0123abcd',
    );

    expect(await EncryptionService.retireLegacyKey(), isFalse);
    expect(EncryptionService.hasLegacyKey, isTrue, reason: 'still readable for the other tab\'s rows');

    other.close();
    expect(await EncryptionService.retireLegacyKey(), isTrue);
    expect(EncryptionService.hasLegacyKey, isFalse);
  });

  test('releasing keys in memory touches nothing in storage', () async {
    await EncryptionService.init();
    final stored = await const FlutterSecureStorage().read(key: 'aura_db_encryption_key');

    EncryptionService.releaseKeysInMemory();

    expect(EncryptionService.isInitialized, isFalse);
    expect(await const FlutterSecureStorage().read(key: 'aura_db_encryption_key'), stored);
  });
}
