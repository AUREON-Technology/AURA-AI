import 'package:flutter/foundation.dart';

import 'aura_secure_storage.dart';

/// The GitHub token the Automations page asked a person to type and kept here. The page is gone
/// (2026-12-30) and nothing reads the token: GitHub is connected from Settings > Connected apps.
const _githubToken = 'github_pat';

/// Takes secrets no part of the app uses any more off this device. Runs at every start: deleting
/// what is not there costs nothing, and a failure is tried again next time.
Future<void> forgetRemovedSecrets({Future<void> Function(String key)? delete}) async {
  try {
    await (delete ?? (key) => auraSecureStorage.delete(key: key))(_githubToken);
  } catch (e) {
    debugPrint('[storage] old GitHub token not removed: $e');
  }
}
