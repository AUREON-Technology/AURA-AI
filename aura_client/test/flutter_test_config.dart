// Runs before every test file (Flutter's test convention).
//
// The network layer reads the saved active workspace from shared_preferences before choosing a
// request's scope (SaaS P1-F2), and in a widget test an unmocked SharedPreferences never answers
// inside the fake clock -- every request would wait forever. Give each file the empty store a
// real device starts with; a test that needs saved values still sets its own.
//
// It also keeps every test off the internet (see support/network_guard.dart).

import 'dart:async';
import 'dart:io';

import 'package:shared_preferences/shared_preferences.dart';

import 'support/network_guard.dart';

Future<void> testExecutable(FutureOr<void> Function() testMain) async {
  HttpOverrides.global = NetworkGuard();
  SharedPreferences.setMockInitialValues({});
  await testMain();
}
