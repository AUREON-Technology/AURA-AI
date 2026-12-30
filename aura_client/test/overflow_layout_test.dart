import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';

import 'package:aura_client/core/ai/chat_files/chat_files.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/chat/data/active_agent.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_header.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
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

  testWidgets('a started chat shows its own name, New chat and the three dots', (tester) async {
    for (final size in [_phoneSize, _compactPhoneSize]) {
      await _pumpMobileChatHeader(
        tester,
        size,
        conversationId: 'c1',
        extra: [
          chatMessagesStreamProvider('c1').overrideWith((ref) => Stream.value(const [])),
          chatFilesCapabilitiesProvider.overrideWith((ref) async => ChatFilesCapabilities.off),
          conversationTitlesProvider.overrideWith(
            (ref) => Stream.value(const {'c1': 'A long first question about two slow days in Aswan with no walking'}),
          ),
          conversationSettingsProvider.overrideWith((ref) => Stream.value(const <String, ChatConversation>{})),
        ],
      );
      await tester.pump();
      expect(tester.takeException(), isNull);
      expect(tester.widget<Text>(find.byKey(const ValueKey('chat-title'))).data, startsWith('A long first question'));
      expect(find.byKey(const ValueKey('chat-header-new')), findsOneWidget);
      expect(find.byKey(const ValueKey('chat-more-button')), findsOneWidget);
      // Nothing to say about the context until it is nearly full.
      expect(find.byKey(const ValueKey('chat-context-meter')), findsNothing);
    }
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
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: ChatHeader(isMobile: true, startedConversationId: conversationId),
        ),
      ),
    ),
  );
  await tester.pump();
}
