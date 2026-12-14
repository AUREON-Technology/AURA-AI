import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/chat/data/active_agent.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_header.dart';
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
}

void _noop() {}

Future<void> _pumpMobileChatHeader(WidgetTester tester, Size size) async {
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
      ],
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        home: Scaffold(
          body: ChatHeader(isMobile: true, onOpenDrawer: () {}),
        ),
      ),
    ),
  );
  await tester.pump();
}
