// W-09: the storage backend drift picks on the web reaches the UI.
import 'package:aura_client/core/database/connection/local_storage_status.dart';
import 'package:aura_client/core/sync/sync_alert_banner.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('drift storage implementations map to durability', () {
    for (final name in ['opfsShared', 'opfsLocks', 'sharedIndexedDb']) {
      expect(LocalStorageStatus.fromImplementationName(name), LocalStorageStatus.durable, reason: name);
    }
    expect(LocalStorageStatus.fromImplementationName('unsafeIndexedDb'), LocalStorageStatus.unsafeAcrossTabs);
    expect(LocalStorageStatus.fromImplementationName('inMemory'), LocalStorageStatus.inMemory);
    expect(LocalStorageStatus.fromImplementationName('somethingNew'), LocalStorageStatus.inMemory,
        reason: 'an unknown backend is not assumed durable');
    expect(LocalStorageStatus.durable.warrantsWarning, isFalse);
    expect(LocalStorageStatus.inMemory.warrantsWarning, isTrue);
    expect(LocalStorageStatus.openFailed.warrantsWarning, isTrue);
  });

  testWidgets('a non-durable backend shows a dismissible banner; durable shows nothing', (tester) async {
    localStorageStatusSource.value = LocalStorageStatus.durable;
    addTearDown(() => localStorageStatusSource.value = LocalStorageStatus.durable);
    final container = ProviderContainer();
    addTearDown(container.dispose);
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: const MaterialApp(
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: SyncAlertBanner()),
      ),
    ));
    expect(find.textContaining('not saving data'), findsNothing);

    localStorageStatusSource.value = LocalStorageStatus.inMemory;
    await tester.pump();
    expect(find.textContaining('not saving data on this device'), findsOneWidget);

    await tester.tap(find.text('Dismiss'));
    await tester.pump();
    expect(find.textContaining('not saving data'), findsNothing);
  });
}
