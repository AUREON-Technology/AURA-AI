// UX-01 / UX-02: the calendar's day cells and the Automations tabs were bare GestureDetectors:
// no keyboard focus, no pointer cursor, nothing for a screen reader. They now go through
// AuraTapTarget.
import 'dart:ui' show Tristate;

import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/core/design_system/components/aura_tap_target.dart';
import 'package:aura_client/features/automations/presentation/automations_page.dart';
import 'package:aura_client/features/automations/presentation/automations_view_model.dart';
import 'package:aura_client/features/calendar/presentation/calendar_view_model.dart';
import 'package:aura_client/features/calendar/presentation/widgets/calendar_month_grid.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:intl/intl.dart';

Widget _app(Widget child) => MaterialApp(
      theme: AuraThemeV2.light,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: SingleChildScrollView(child: child)),
    );

void main() {
  setUpAll(() => initializeDateFormatting('en'));

  group('calendar day cells', () {
    testWidgets('are buttons with a full-date label and a selected state', (tester) async {
      final handle = tester.ensureSemantics();
      final container = ProviderContainer();
      addTearDown(container.dispose);
      container.read(calendarViewModelProvider.notifier)
        ..selectDate(DateTime(2026, 3, 12))
        ..state = CalendarUiState(
          selectedDate: DateTime(2026, 3, 12),
          currentMonthDate: DateTime(2026, 3, 1),
        );

      await tester.pumpWidget(UncontrolledProviderScope(
        container: container,
        child: _app(const CalendarMonthGrid(eventsByDay: {})),
      ));

      final label = DateFormat.yMMMMEEEEd().format(DateTime(2026, 3, 12));
      final selected = tester.getSemantics(find.bySemanticsLabel(label));
      // ignore: deprecated_member_use
      expect(selected.flagsCollection.isButton, isTrue);
      // ignore: deprecated_member_use
      expect(selected.flagsCollection.isSelected, Tristate.isTrue);
      expect(selected.label, contains('2026'));
      expect(selected.label, contains('March'));

      final other = tester.getSemantics(
        find.bySemanticsLabel(DateFormat.yMMMMEEEEd().format(DateTime(2026, 3, 13))),
      );
      // ignore: deprecated_member_use
      expect(other.flagsCollection.isSelected, Tristate.isFalse);
      handle.dispose();
    });

    testWidgets('take keyboard focus and select on Enter', (tester) async {
      final container = ProviderContainer();
      addTearDown(container.dispose);
      container.read(calendarViewModelProvider.notifier).state = CalendarUiState(
        selectedDate: DateTime(2026, 3, 12),
        currentMonthDate: DateTime(2026, 3, 1),
      );
      await tester.pumpWidget(UncontrolledProviderScope(
        container: container,
        child: _app(const CalendarMonthGrid(eventsByDay: {})),
      ));

      // Tab until focus reaches a day cell, then activate it with the keyboard.
      final target = DateFormat.yMMMMEEEEd().format(DateTime(2026, 3, 20));
      for (var i = 0; i < 60; i++) {
        await tester.sendKeyEvent(LogicalKeyboardKey.tab);
        await tester.pump();
        if (_focusedLabel(tester) == target) break;
      }
      expect(_focusedLabel(tester), target, reason: 'the 20th must be reachable with Tab');
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pump();
      expect(container.read(calendarViewModelProvider).selectedDate.day, 20);
    });

    testWidgets('show a pointer cursor on hover', (tester) async {
      final container = ProviderContainer();
      addTearDown(container.dispose);
      container.read(calendarViewModelProvider.notifier).state = CalendarUiState(
        selectedDate: DateTime(2026, 3, 12),
        currentMonthDate: DateTime(2026, 3, 1),
      );
      await tester.pumpWidget(UncontrolledProviderScope(
        container: container,
        child: _app(const CalendarMonthGrid(eventsByDay: {})),
      ));
      final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
      await mouse.addPointer(location: Offset.zero);
      addTearDown(mouse.removePointer);
      await mouse.moveTo(tester.getCenter(find.text('15')));
      await tester.pump();
      expect(
        RendererBinding.instance.mouseTracker.debugDeviceActiveCursor(1),
        SystemMouseCursors.click,
      );
    });
  });

  group('Automations tabs', () {
    testWidgets('are buttons; the active one is selected', (tester) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(ProviderScope(child: _app(const AutomationsTabs())));

      final gmail = tester.getSemantics(find.bySemanticsLabel('Gmail Inbox Analyzer'));
      // ignore: deprecated_member_use
      expect(gmail.flagsCollection.isButton, isTrue);
      // ignore: deprecated_member_use
      expect(gmail.flagsCollection.isSelected, Tristate.isTrue);
      final github = tester.getSemantics(find.bySemanticsLabel('GitHub Issue Importer'));
      // ignore: deprecated_member_use
      expect(github.flagsCollection.isSelected, Tristate.isFalse);
      handle.dispose();
    });

    testWidgets('can be reached and chosen with the keyboard', (tester) async {
      final container = ProviderContainer();
      addTearDown(container.dispose);
      await tester.pumpWidget(UncontrolledProviderScope(
        container: container,
        child: _app(const AutomationsTabs()),
      ));
      for (var i = 0; i < 10 && _focusedLabel(tester) != 'GitHub Issue Importer'; i++) {
        await tester.sendKeyEvent(LogicalKeyboardKey.tab);
        await tester.pump();
      }
      expect(_focusedLabel(tester), 'GitHub Issue Importer');
      await tester.sendKeyEvent(LogicalKeyboardKey.space);
      await tester.pump();
      expect(container.read(automationsViewModelProvider), 1);
    });
  });
}

String? _focusedLabel(WidgetTester tester) {
  final ctx = FocusManager.instance.primaryFocus?.context;
  if (ctx == null) return null;
  String? label;
  (ctx as Element).visitAncestorElements((e) {
    if (e.widget is AuraTapTarget) {
      label = (e.widget as AuraTapTarget).semanticLabel;
      return false;
    }
    return true;
  });
  return label;
}
