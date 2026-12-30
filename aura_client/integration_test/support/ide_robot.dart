/// Page object for the Desktop IDE: launches the real [AuraApp] and drives it.
///
/// What is swapped out, and only this: sign-in and onboarding (no Firebase here), the OS folder
/// dialog, secure storage and preferences (kept in memory), and where files are stored. The
/// widgets, router, database, encryption, window setup and daemon clients are the app's own.
library;

import 'dart:io';
import 'dart:ui' as ui;

import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/hostd/hostd_operator_secret.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/editor/editor_tab_bar.dart';
import 'package:aura_client/desktop/editor/providers/flutter_code_editor_provider.dart';
import 'package:aura_client/desktop/explorer/explorer_panel.dart';
import 'package:aura_client/desktop/shell/desktop_shortcuts.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/window/window_chrome.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/onboarding/presentation/onboarding_gate.dart';
import 'package:aura_client/features/sync/sync_engine.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:aura_client/main.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider_platform_interface/path_provider_platform_interface.dart';

import 'e2e_env.dart';

class _SignedIn extends AuthNotifier {
  @override
  Future<UserProfile?> build() async => UserProfile(id: 'e2e', email: 'e2e@example.test', displayName: 'E2E');

  @override
  Future<String?> getIdToken() async => null;
}

class _Identity extends Fake implements IdentityService {
  @override
  IdentityUser? get current => null;

  @override
  List<String> linkedProviders() => const ['password'];

  @override
  Future<List<SecondFactor>> secondFactors() async => const [];
}

class _Onboarded extends OnboardingGate {
  @override
  bool? build() => true;
}

class _FolderDialog extends FilePicker {
  String? answer;

  @override
  Future<String?> getDirectoryPath({
    String? dialogTitle,
    bool lockParentWindow = false,
    String? initialDirectory,
  }) async =>
      answer;
}

class IdeRobot {
  IdeRobot(this.tester, {required this.profileDir, required this.windowChrome});

  final WidgetTester tester;
  final String profileDir;
  final WindowChrome windowChrome;

  final AppLocalizations l10n = lookupAppLocalizations(const Locale('en'));

  /// Layout overflows seen so far. A journey about behaviour is not failed by one; the journey
  /// about layout asserts this is empty.
  final overflows = <String>[];
  final _folderDialog = _FolderDialog();
  final _shotKey = GlobalKey();
  ProviderContainer? _container;

  ProviderContainer get container => _container!;

  Future<void> launch() async {
    PathProviderPlatform.instance = SandboxPaths(profileDir);
    FilePicker.platform = _folderDialog;
    EncryptionService.debugResetKeyForTesting();
    await EncryptionService.init();
    tester.testTextInput.register();
    HostdOperatorSecret.set(e2eOperatorSecret);

    final container = ProviderContainer(
      overrides: [
        authProvider.overrideWith(_SignedIn.new),
        identityServiceProvider.overrideWithValue(_Identity()),
        onboardingGateProvider.overrideWith(_Onboarded.new),
        windowChromeProvider.overrideWithValue(windowChrome),
      ],
    );
    _container = container;
    await container.read(authProvider.future);
    await tester.pumpWidget(
      RepaintBoundary(
        key: _shotKey,
        child: UncontrolledProviderScope(container: container, child: const AuraApp()),
      ),
    );
    await pumpFor(const Duration(seconds: 1));
  }

  /// Ends the app without the close hook that flushes unsaved text, as a kill would.
  Future<void> shutDown() async {
    if (_container == null) return;
    // The sync that signing in starts finishes first. A killed process takes it along, but here
    // the process lives on, and closing the database under a query that is still running reports
    // an error from the database layer after the test is over.
    final giveUp = DateTime.now().add(const Duration(seconds: 30));
    do {
      await pumpFor(const Duration(milliseconds: 500));
    } while (container.read(syncEngineProvider) == SyncState.syncing && DateTime.now().isBefore(giveUp));
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump(const Duration(milliseconds: 200));
    _container!.dispose();
    _container = null;
    await tester.pump(const Duration(seconds: 1));
  }

  // -- waiting ------------------------------------------------------------------------------

  Future<void> pumpFor(Duration duration) async {
    final end = DateTime.now().add(duration);
    while (DateTime.now().isBefore(end)) {
      await tester.pump(const Duration(milliseconds: 100));
    }
  }

  /// Pumps until [condition] holds. `pumpAndSettle` never returns here: the caret blinks and
  /// the daemon is polled for as long as the shell is up.
  Future<void> waitUntil(
    String what,
    bool Function() condition, {
    Duration timeout = const Duration(seconds: 20),
  }) async {
    final end = DateTime.now().add(timeout);
    while (!condition()) {
      if (DateTime.now().isAfter(end)) fail('Timed out after ${timeout.inSeconds}s waiting for $what');
      await tester.pump(const Duration(milliseconds: 100));
    }
  }

  // `describeMatch`, not `toString()`: that one evaluates the finder, which throws while a widget
  // it matched is being removed.
  Future<void> waitFor(Finder finder, {String? what, Duration timeout = const Duration(seconds: 20)}) => waitUntil(
        what ?? finder.describeMatch(Plurality.one),
        () => finder.evaluate().isNotEmpty,
        timeout: timeout,
      );

  Future<void> waitGone(Finder finder, {String? what, Duration timeout = const Duration(seconds: 20)}) => waitUntil(
        what ?? '${finder.describeMatch(Plurality.many)} to go',
        () => finder.evaluate().isEmpty,
        timeout: timeout,
      );

  /// Where the keyboard is, for a shortcut that did not do anything.
  String describeFocus() {
    final focused = FocusManager.instance.primaryFocus;
    final inShell = focused?.context?.findAncestorWidgetOfExactType<DesktopShortcuts>() != null;
    return 'lifecycle=${WidgetsBinding.instance.lifecycleState?.name} '
        'focus=${focused?.debugLabel ?? focused?.context?.widget.runtimeType} insideShortcuts=$inShell';
  }

  // -- input --------------------------------------------------------------------------------

  Future<void> tap(Finder finder) async {
    await waitFor(finder);
    await tester.ensureVisible(finder.first);
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tap(finder.first);
    await pumpFor(const Duration(milliseconds: 400));
  }

  Future<void> ctrl(LogicalKeyboardKey key) async {
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(key);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await pumpFor(const Duration(milliseconds: 400));
  }

  // -- journeys -----------------------------------------------------------------------------

  /// Welcome page -> Open Folder -> the folder dialog answers [path] -> the grant offer.
  Future<void> openFolder(String path, {bool grant = true}) async {
    _folderDialog.answer = path;
    await waitUntil(
      'the daemon to report it is paired',
      () => container.read(hostNotifierProvider).isConnected,
    );
    await tap(find.text(l10n.workspaceOpenFolder));
    await waitFor(find.text(l10n.explorerGrantTitle), what: 'the grant offer');
    await tap(find.text(grant ? l10n.explorerGrant : l10n.workspaceNotNow));
    await waitGone(find.text(l10n.explorerGrantTitle));
  }

  Finder inExplorer(String name) => find.descendant(of: find.byType(ExplorerPanel), matching: find.text(name));

  Finder tabTitled(String name) => find.descendant(of: find.byType(EditorTabBar), matching: find.text(name));

  Finder get editorField =>
      find.descendant(of: find.byType(FlutterCodeEditorWidget), matching: find.byType(EditableText));

  String get editorText => tester.widget<EditableText>(editorField.first).controller.text;

  Future<void> openFromExplorer(String name) async {
    await tap(inExplorer(name));
    await waitFor(tabTitled(name), what: 'a tab for $name');
    await waitFor(editorField, what: 'the editor');
  }

  /// Replaces the whole file the way a person does: select all, then type or paste. Replacing
  /// the text without selecting it first is not something an editor can be asked to do --
  /// `CodeController` works out what changed from the cursor, and garbles such a change.
  Future<void> typeInEditor(String text) async {
    await clickIntoEditor();
    await ctrl(LogicalKeyboardKey.keyA);
    await tester.enterText(editorField.first, text);
    await pumpFor(const Duration(milliseconds: 400));
  }

  Future<void> clickIntoEditor() async {
    await waitFor(editorField, what: 'the editor');
    await tester.showKeyboard(editorField.first);
    await pumpFor(const Duration(milliseconds: 200));
  }

  bool get activeTabIsDirty => container.read(editorNotifierProvider).activeTab?.isDirty ?? false;

  // -- artifacts ----------------------------------------------------------------------------

  Future<void> screenshot(String name) async {
    final boundary = _shotKey.currentContext?.findRenderObject();
    if (boundary is! RenderRepaintBoundary) return;
    final image = await boundary.toImage();
    final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
    image.dispose();
    if (bytes == null) return;
    final file = File(p.join(artifactsDir, '$name.png'))..parent.createSync(recursive: true);
    file.writeAsBytesSync(bytes.buffer.asUint8List());
    debugPrint('screenshot: ${file.path}');
  }
}

/// What [initWindowChrome] needs from `main()`.
Future<WindowChrome> initE2eWindowChrome() => initWindowChrome(
      beforeClose: () async {},
      hideSystemTitleBar: hidesSystemTitleBar(defaultTargetPlatform),
    );
