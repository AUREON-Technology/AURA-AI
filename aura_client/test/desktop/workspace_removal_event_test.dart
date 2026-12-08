// Removing a workspace tells the rest of the IDE (Q-2: its terminals end with it). Switching to
// another workspace must not.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  late AppDatabase db;
  late IdeEventBus bus;
  late List<IdeEvent> events;
  late WorkspaceNotifier notifier;

  setUp(() async {
    db = AppDatabase.forTesting(NativeDatabase.memory());
    bus = IdeEventBus();
    events = [];
    bus.stream.listen(events.add);
    notifier = WorkspaceNotifier(db, bus);
    await notifier.createWorkspace(id: 'a', rootPath: '/r/a', displayName: 'a');
    await notifier.createWorkspace(id: 'b', rootPath: '/r/b', displayName: 'b');
    events.clear();
  });

  tearDown(() async {
    notifier.dispose();
    await bus.close();
    await db.close();
  });

  test('removeWorkspace publishes WorkspaceRemoved for that workspace', () async {
    await notifier.removeWorkspace('a');
    await Future<void>.delayed(Duration.zero);

    expect(events.whereType<WorkspaceRemoved>().map((e) => e.workspaceId), ['a']);
  });

  test('switching workspace publishes WorkspaceOpened and never WorkspaceRemoved', () async {
    await notifier.setActiveWorkspace('a');
    await Future<void>.delayed(Duration.zero);

    expect(events.whereType<WorkspaceOpened>(), isNotEmpty);
    expect(events.whereType<WorkspaceRemoved>(), isEmpty);
  });
}
