// MOB-8: a live voice session that ended on a failure says what happened in plain words and
// offers Retry, which starts it again in the same conversation.

import 'package:aura_client/core/ai/voice/voice_language.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/voice_live/presentation/live_voice_page.dart';
import 'package:aura_client/features/voice_live/presentation/live_voice_state.dart';
import 'package:aura_client/features/voice_live/presentation/live_voice_view_model.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

class _Vm extends LiveVoiceViewModel {
  _Vm(this.initial);

  final LiveVoiceState initial;
  final starts = <String?>[];

  @override
  LiveVoiceState build() => initial;

  @override
  Future<void> startSession({String? conversationId}) async => starts.add(conversationId);

  @override
  Future<void> endSession() async {}
}

Future<_Vm> _pump(WidgetTester tester, LiveVoiceState state) async {
  SharedPreferences.setMockInitialValues({});
  final vm = _Vm(state);
  await tester.pumpWidget(ProviderScope(
    overrides: [
      appLanguageCodeProvider.overrideWithValue('en'),
      liveVoiceViewModelProvider.overrideWith(() => vm),
    ],
    child: MaterialApp(
      theme: AuraThemeV2.dark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: const LiveVoicePage(),
    ),
  ));
  // The orb animates for ever: pump frames, never settle.
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 50));
  return vm;
}

void main() {
  testWidgets('a failed session shows the plain message and Retry starts it again', (tester) async {
    final vm = await _pump(
      tester,
      LiveVoiceState(phase: 'error', error: _en.voiceLiveMicDenied, sessionId: 'conv-7'),
    );
    expect(find.text(_en.voiceLiveMicDenied), findsOneWidget);
    final opened = vm.starts.length;

    await tester.tap(find.byKey(const Key('live-voice-retry')));
    await tester.pump();
    expect(vm.starts.length, opened + 1);
    expect(vm.starts.last, 'conv-7', reason: 'the same conversation');
  });

  testWidgets('a notice during a working session offers no Retry', (tester) async {
    await _pump(tester, LiveVoiceState(phase: 'listening', error: _en.voiceSocketDisconnected));
    expect(find.byKey(const Key('live-voice-error')), findsOneWidget);
    expect(find.byKey(const Key('live-voice-retry')), findsNothing);
  });
}
