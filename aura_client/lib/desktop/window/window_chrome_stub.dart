/// The window as the operating system made it: no window plugin. Used on the web, and on
/// desktop when window management cannot start (see `window_chrome_io.dart`).
library;

import 'dart:ui' show AppExitType;

import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';

import 'window_chrome.dart';

/// Ends the app through the framework, which needs no window plugin.
Future<void> exitApp() async {
  await ServicesBinding.instance.exitApplication(AppExitType.required);
}

/// The system title bar keeps its own buttons, so only [close] has anything to do.
class SystemWindowChrome implements WindowChrome {
  const SystemWindowChrome();

  @override
  bool get isCustom => false;

  @override
  Future<void> minimize() async {}

  @override
  Future<void> toggleMaximize() async {}

  @override
  Future<void> close(Future<void> Function() beforeClose) async {
    await runBeforeClose(beforeClose);
    await exitApp();
  }

  @override
  Widget dragArea({required Widget child}) => child;

  @override
  Widget resizeArea({required Widget child}) => child;
}

/// Where there is no `dart:io` there is no window to manage.
Future<WindowChrome> initWindowChrome({
  Future<void> Function()? beforeClose,
  bool hideSystemTitleBar = false,
}) async =>
    const SystemWindowChrome();
