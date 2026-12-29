/// The person's update choice on this device: whether new versions download and install by
/// themselves. Kept in SharedPreferences, never synced: each device decides for itself.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// The one channel installed apps read: the releases the owner publishes with `deploy_app.ps1`.
/// (`preview`, release-train.yml's hand-started trial builds, is read by no app.)
const String kUpdateChannel = 'stable';

class UpdatePreferences {
  const UpdatePreferences({this.autoUpdate = true, this.loaded = false, this.installPermissionAsked = false});

  /// Download a new version as soon as it is found, and install it when nobody is using AURA: as the
  /// desktop app closes, or after the person has left the phone app (`android_background_install.dart`).
  /// Off: AURA only says that a version is available.
  final bool autoUpdate;

  /// Whether the saved choices have been read. Until then nothing asks the person anything.
  final bool loaded;

  /// Android: the one-time "Let AURA update itself" card has been answered.
  final bool installPermissionAsked;

  UpdatePreferences copyWith({bool? autoUpdate, bool? loaded, bool? installPermissionAsked}) => UpdatePreferences(
        autoUpdate: autoUpdate ?? this.autoUpdate,
        loaded: loaded ?? this.loaded,
        installPermissionAsked: installPermissionAsked ?? this.installPermissionAsked,
      );
}

/// The key from when this only downloaded: someone who switched that off does not want installs either.
const _autoUpdateKey = 'aura.update.autoDownload';
const _permissionAskedKey = 'aura.update.installPermissionAsked';

class UpdatePreferencesNotifier extends Notifier<UpdatePreferences> {
  @override
  UpdatePreferences build() {
    _load();
    return const UpdatePreferences();
  }

  Future<void> _load() async {
    var loaded = const UpdatePreferences(loaded: true);
    try {
      final prefs = await SharedPreferences.getInstance();
      loaded = UpdatePreferences(
        loaded: true,
        autoUpdate: prefs.getBool(_autoUpdateKey) ?? true,
        installPermissionAsked: prefs.getBool(_permissionAskedKey) ?? false,
      );
    } catch (_) {
      // No preferences store (a test, a broken install): the defaults stand.
    }
    if (ref.mounted && !state.loaded) state = loaded;
  }

  Future<void> setAutoUpdate(bool value) async {
    state = state.copyWith(autoUpdate: value, loaded: true);
    await _save(_autoUpdateKey, value);
  }

  Future<void> setInstallPermissionAsked() async {
    state = state.copyWith(installPermissionAsked: true, loaded: true);
    await _save(_permissionAskedKey, true);
  }

  Future<void> _save(String key, bool value) async {
    try {
      await (await SharedPreferences.getInstance()).setBool(key, value);
    } catch (_) {}
  }
}

final updatePreferencesProvider =
    NotifierProvider<UpdatePreferencesNotifier, UpdatePreferences>(UpdatePreferencesNotifier.new);
