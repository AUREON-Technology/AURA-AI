// IDE-8: the bottom panel's height was clamped to fixed bounds (120 to 640 px) that knew nothing
// of the window, so on a short window the panel could take the whole column and leave the editor
// nothing. It now leaves the editor kMinEditorHeight, and is clamped again when the window changes.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('clampBottomPanelHeight', () {
    test('without a known window, only the fixed bounds apply', () {
      expect(clampBottomPanelHeight(5000), LayoutNotifier.maxBottomPanelHeight);
      expect(clampBottomPanelHeight(1), LayoutNotifier.minBottomPanelHeight);
      expect(clampBottomPanelHeight(300), 300);
    });

    test('leaves the editor its minimum height', () {
      // 500 px shared: the panel may have 380 of them, the editor keeps 120.
      expect(clampBottomPanelHeight(640, availableHeight: 500), 500 - kMinEditorHeight);
      expect(clampBottomPanelHeight(200, availableHeight: 500), 200);
    });

    test('a tall window still stops at the fixed maximum', () {
      expect(clampBottomPanelHeight(2000, availableHeight: 3000), LayoutNotifier.maxBottomPanelHeight);
    });

    test('on a window too short for both minimums the editor keeps its share', () {
      expect(clampBottomPanelHeight(200, availableHeight: 200), 200 - kMinEditorHeight);
      expect(clampBottomPanelHeight(200, availableHeight: 90), 0);
    });

    test('an unbounded column is treated as unknown', () {
      expect(clampBottomPanelHeight(5000, availableHeight: double.infinity), LayoutNotifier.maxBottomPanelHeight);
    });
  });

  group('LayoutNotifier', () {
    late AppDatabase db;
    late IdeEventBus eventBus;

    setUp(() async {
      await EncryptionService.init();
      db = AppDatabase.forTesting(NativeDatabase.memory());
      eventBus = IdeEventBus();
    });

    tearDown(() async {
      await eventBus.close();
      await db.close();
    });

    Future<LayoutNotifier> opened() async {
      final notifier = LayoutNotifier(db, eventBus);
      addTearDown(notifier.dispose);
      eventBus.publish(const WorkspaceOpened('ws-ide8'));
      await Future<void>.delayed(const Duration(milliseconds: 50));
      return notifier;
    }

    test('a drag stops where the editor would drop below its minimum', () async {
      final notifier = await opened();
      notifier.setBottomPanelAvailableHeight(400);
      notifier.adjustBottomPanelHeight(1000);
      expect(notifier.state.bottomPanelHeight, 400 - kMinEditorHeight);
    });

    test('a shorter window shrinks a panel that no longer fits, and only then', () async {
      final notifier = await opened();
      notifier.setBottomPanelHeight(500);
      notifier.setBottomPanelAvailableHeight(900);
      expect(notifier.state.bottomPanelHeight, 500, reason: 'it still fits');

      notifier.setBottomPanelAvailableHeight(450);
      expect(notifier.state.bottomPanelHeight, 450 - kMinEditorHeight);
      expect(notifier.bottomPanelAvailableHeight, 450);
    });

    test('dragging works from the clamped height, not the larger one it replaced', () async {
      final notifier = await opened();
      notifier.setBottomPanelHeight(600);
      notifier.setBottomPanelAvailableHeight(400);
      notifier.adjustBottomPanelHeight(-30);
      expect(notifier.state.bottomPanelHeight, 400 - kMinEditorHeight - 30);
    });

    test('an infinite height is ignored', () async {
      final notifier = await opened();
      notifier.setBottomPanelAvailableHeight(double.infinity);
      expect(notifier.bottomPanelAvailableHeight, isNull);
    });
  });
}
