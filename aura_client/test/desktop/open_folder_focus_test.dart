/// The IDE's shortcuts only hear keys while focus is inside the shell. Opening a folder takes
/// the welcome page (which held focus) away while the grant offer is up, so closing the offer
/// used to leave focus on the page around the shell, with every shortcut dead until a click.
library;

import 'dart:io';

import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/desktop/editor/quick_open_dialog.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'ide_app_harness.dart';

class _Picker extends FilePicker {
  _Picker(this.path);

  final String path;

  @override
  Future<String?> getDirectoryPath({
    String? dialogTitle,
    bool lockParentWindow = false,
    String? initialDirectory,
  }) async =>
      path;
}

/// Running and paired, so Open Folder offers to share the folder with it.
class _PairedHostd extends HostdControlClient {
  _PairedHostd() : super(discoverEndpoint: () async => null);

  @override
  Future<Map<String, dynamic>> status() async {
    await Future<void>.delayed(const Duration(milliseconds: 1));
    return {'authenticated': true};
  }

  @override
  Future<List<Map<String, dynamic>>> tasksList() async => const [];
}

void main() {
  final harness = IdeAppHarness()..register();
  late Directory folder;

  setUp(() => folder = Directory.systemTemp.createTempSync('aura_focus_'));
  tearDown(() => folder.deleteSync(recursive: true));

  testWidgets('Ctrl+P works right after opening a folder and answering the grant offer', (tester) async {
    FilePicker.platform = _Picker(folder.path);
    final l10n = lookupAppLocalizations(const Locale('en'));

    await harness.withApp(
      tester,
      TargetPlatform.windows,
      // Only the control client says "paired", which is what raises the offer. With the status
      // poll left at its default the Explorer lists the folder itself, with no button on it that
      // the test font would be too wide for.
      control: _PairedHostd(),
      (router, container) async {
        await tester.tap(find.text(l10n.workspaceOpenFolder));
        await settle(tester);
        await tester.tap(find.text(l10n.workspaceNotNow));
        await settle(tester);

        await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
        await tester.sendKeyEvent(LogicalKeyboardKey.keyP);
        await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
        await settle(tester);

        expect(find.byType(QuickOpenDialog), findsOneWidget);
      },
    );
  });
}
