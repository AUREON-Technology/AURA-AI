// The chat design polish: the Files changed card after the Engineer's work, and the Latest
// button that brings a reader who scrolled up back to the newest text while AURA answers.
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_scroll.dart';
import 'package:aura_client/features/chat/presentation/widgets/files_changed_card.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

final en = AppLocalizationsEn();

Widget _app(Widget child) => MaterialApp(
      theme: AuraThemeV2.dark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: child),
    );

const _created = TurnStep(
  stepId: 'a',
  status: 'succeeded',
  tool: 'write_file',
  path: 'lib/new_screen.dart',
  added: 40,
  removed: 0,
  diff: '@@ -0,0 +1,2 @@\n+a\n+b\n',
);
const _edited = TurnStep(
  stepId: 'b',
  status: 'succeeded',
  tool: 'edit_file',
  path: 'lib/main.dart',
  added: 3,
  removed: 1,
  diff: '@@ -5 +5,3 @@\n-x\n+y\n',
);
const _editedAgain = TurnStep(
  stepId: 'c',
  status: 'succeeded',
  tool: 'edit_file',
  path: 'lib/main.dart',
  added: 2,
  removed: 2,
  diff: '@@ -9 +9 @@\n-p\n+q\n',
);
const _failedEdit = TurnStep(stepId: 'd', status: 'failed', tool: 'edit_file', path: 'lib/broken.dart');
const _command = TurnStep(stepId: 'e', status: 'succeeded', tool: 'run_command', command: 'flutter test');

void main() {
  group('changed files', () {
    test('adds up each file over its steps, marks the created one, and skips failures', () {
      final files = changedFiles(const [_created, _edited, _command, _editedAgain, _failedEdit]);
      expect(files.map((f) => f.path), ['lib/new_screen.dart', 'lib/main.dart']);
      expect(files[0].isNew, isTrue);
      expect(files[1].isNew, isFalse);
      expect(files[1].added, 5);
      expect(files[1].removed, 3);
      expect(files[1].diffs, hasLength(2));
    });

    testWidgets('the card lists each file, the New badge and the totals, and opens every change', (tester) async {
      await tester.pumpWidget(_app(const SingleChildScrollView(child: FilesChangedCard(steps: [_created, _edited]))));
      expect(find.text(en.chatFilesChangedCount(2)), findsOneWidget);
      expect(find.text('lib/new_screen.dart'), findsOneWidget);
      expect(find.byKey(const Key('files-changed-new-lib/new_screen.dart')), findsOneWidget);
      expect(find.byKey(const Key('files-changed-new-lib/main.dart')), findsNothing);
      // Totals in the header: 43 added, 1 removed.
      expect(find.text('+43'), findsOneWidget);
      expect(find.text('−1'), findsWidgets);

      await tester.tap(find.byKey(const Key('files-changed-open')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('files-changed-sheet')), findsOneWidget);
    });

    testWidgets('shows nothing when no file changed', (tester) async {
      await tester.pumpWidget(_app(const FilesChangedCard(steps: [_command, _failedEdit])));
      expect(find.byKey(const Key('files-changed-card')), findsNothing);
    });
  });

  group('Latest button', () {
    Future<StickyBottomController> pump(WidgetTester tester, {required bool working}) async {
      final controller = StickyBottomController();
      addTearDown(controller.dispose);
      await tester.pumpWidget(_app(Stack(
        children: [
          ListView.builder(
            controller: controller,
            itemCount: 100,
            itemBuilder: (_, i) => SizedBox(height: 50, child: Text('row $i')),
          ),
          Positioned(left: 0, right: 0, bottom: 16, child: Center(
            child: JumpToLatestButton(controller: controller, working: working),
          )),
        ],
      )));
      return controller;
    }

    double opacity(WidgetTester tester) => tester
        .widget<AnimatedOpacity>(
          find.ancestor(of: find.byKey(const Key('chat-jump-to-latest')), matching: find.byType(AnimatedOpacity)),
        )
        .opacity;

    testWidgets('shows while AURA works and the reader has scrolled up, and goes back down', (tester) async {
      final controller = await pump(tester, working: true);
      controller.jumpTo(controller.position.maxScrollExtent);
      await tester.pumpAndSettle();
      expect(opacity(tester), 0);

      controller.jumpTo(0);
      await tester.pumpAndSettle();
      expect(opacity(tester), 1);
      expect(find.text(en.chatJumpToLatest), findsOneWidget);

      await tester.tap(find.byKey(const Key('chat-jump-to-latest')));
      await tester.pumpAndSettle();
      expect(controller.position.pixels, controller.position.maxScrollExtent);
      expect(opacity(tester), 0);
    });

    testWidgets('stays hidden when nothing is being written', (tester) async {
      final controller = await pump(tester, working: false);
      controller.jumpTo(0);
      await tester.pumpAndSettle();
      expect(opacity(tester), 0);
    });
  });
}
