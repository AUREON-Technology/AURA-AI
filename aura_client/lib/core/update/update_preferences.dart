/// The person's update choices on this device: which channel, and whether updates download by
/// themselves. Kept in SharedPreferences, never synced: each device can follow its own channel.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

enum UpdateChannel {
  /// Builds the owner promoted. The default.
  stable,

  /// Every merge to main that reached production, usually several a day.
  preview,
}

class UpdatePreferences {
  const UpdatePreferences({this.channel = UpdateChannel.stable, this.autoDownload = true});

  final UpdateChannel channel;

  /// Download a new build in the background as soon as it is found. Installing still waits for
  /// the person (a restart on desktop, the system's install prompt on Android).
  final bool autoDownload;

  UpdatePreferences copyWith({UpdateChannel? channel, bool? autoDownload}) =>
      UpdatePreferences(channel: channel ?? this.channel, autoDownload: autoDownload ?? this.autoDownload);
}

const _channelKey = 'aura.update.channel';
const _autoDownloadKey = 'aura.update.autoDownload';

class UpdatePreferencesNotifier extends Notifier<UpdatePreferences> {
  @override
  UpdatePreferences build() {
    _load();
    return const UpdatePreferences();
  }

  Future<void> _load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final channel = UpdateChannel.values.asNameMap()[prefs.getString(_channelKey)] ?? UpdateChannel.stable;
      final autoDownload = prefs.getBool(_autoDownloadKey) ?? true;
      if (channel != state.channel || autoDownload != state.autoDownload) {
        state = UpdatePreferences(channel: channel, autoDownload: autoDownload);
      }
    } catch (_) {
      // No preferences store (a test, a broken install): the defaults stand.
    }
  }

  Future<void> setChannel(UpdateChannel channel) async {
    state = state.copyWith(channel: channel);
    try {
      await (await SharedPreferences.getInstance()).setString(_channelKey, channel.name);
    } catch (_) {}
  }

  Future<void> setAutoDownload(bool value) async {
    state = state.copyWith(autoDownload: value);
    try {
      await (await SharedPreferences.getInstance()).setBool(_autoDownloadKey, value);
    } catch (_) {}
  }
}

final updatePreferencesProvider =
    NotifierProvider<UpdatePreferencesNotifier, UpdatePreferences>(UpdatePreferencesNotifier.new);
