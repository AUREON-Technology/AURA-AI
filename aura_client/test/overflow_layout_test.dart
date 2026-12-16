import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/chat/data/active_agent.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_header.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/sync/sync_engine.dart';

const _phoneSize = Size(360, 640);
const _compactPhoneSize = Size(336, 640);

class _HealthCompanionAgent extends ActiveAgent {
  @override
  String build() => 'health_companion';
}

class _IdleSyncEngine extends SyncEngine {
  @override
  SyncState build() => SyncState.synced;
}

void main() {
  testWidgets(
    'section header with a long title ellipsizes instead of overflowing',
    (tester) async {
      await tester.binding.setSurfaceSize(_phoneSize);
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(
        MaterialApp(
          theme: AuraThemeV2.dark,
          home: const Scaffold(
            body: Padding(
              padding: EdgeInsets.all(16),
              child: SizedBox(
                width: 200,
                child: AuraSectionHeader(
                  title:
                      'A very long section title that would overflow a narrow card',
                  actionLabel: 'View all',
                  onAction: _noop,
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('mobile ChatHeader fits at 360 and 336, with no persona picker (ADR-079)', (
    tester,
  ) async {
    for (final size in [_phoneSize, _compactPhoneSize]) {
      await _pumpMobileChatHeader(tester, size);
      expect(tester.takeException(), isNull);
      // The server picks the agent for each message, so the header no longer names one.
      expect(find.text('Health Companion'), findsNothing);
    }
  });

  testWidgets('a started chat names the agent that answered last, with Share moved to the menu', (
    tester,
  ) async {
    final reply = Message(
      id: 'a1',
      conversationId: 'c1',
      role: 'assistant',
      content: 'Here is the plan.',
      agentId: 'auto',
      createdAt: DateTime(2026, 12, 16),
      turnMetaJson: const TurnMeta(continuesAgent: 'coding_agent').encode(),
    );
    for (final size in [_phoneSize, _compactPhoneSize]) {
      await _pumpMobileChatHeader(
        tester,
        size,
        conversationId: 'c1',
        extra: [chatMessagesStreamProvider('c1').overrideWith((ref) => Stream.value([reply]))],
      );
      await tester.pump();
      expect(tester.takeException(), isNull);
      expect(find.byKey(const ValueKey('chat-mobile-title-agent')), findsOneWidget);
      expect(find.text('Coding Agent'), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-settings-button')), findsNothing,
          reason: 'on a phone the title line opens the settings');
    }
  });

  test('the title names the newest reply\'s agent, and none for an automatic one', () {
    Message m(String id, int minute, {String? agent, TurnMeta meta = const TurnMeta()}) => Message(
          id: id,
          conversationId: 'c1',
          role: 'assistant',
          content: '',
          agentId: agent,
          createdAt: DateTime(2026, 12, 16, 10, minute),
          turnMetaJson: meta.encode(),
        );
    expect(latestAnsweringAgent(const []), isNull);
    expect(latestAnsweringAgent([m('a', 1, agent: 'auto')]), isNull);
    expect(
      latestAnsweringAgent([
        m('b', 2, agent: 'auto', meta: const TurnMeta(resolvedAgent: 'research_agent')),
        m('a', 1, agent: 'engineer'),
      ]),
      'research_agent',
    );
  });
}

void _noop() {}

Future<void> _pumpMobileChatHeader(
  WidgetTester tester,
  Size size, {
  String? conversationId,
  List<Override> extra = const [],
}) async {
  await tester.binding.setSurfaceSize(size);
  addTearDown(() => tester.binding.setSurfaceSize(null));
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);

  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        activeAgentIdProvider.overrideWith(_HealthCompanionAgent.new),
        syncEngineProvider.overrideWith(_IdleSyncEngine.new),
        // The sync indicator also shows parked outbox rows, read from the
        // database; this layout test has none.
        parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0)),
        ...extra,
      ],
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        home: Scaffold(
          body: ChatHeader(isMobile: true, onOpenDrawer: () {}, settingsConversationId: conversationId),
        ),
      ),
    ),
  );
  await tester.pump();
}
