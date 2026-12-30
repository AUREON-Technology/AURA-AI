/// Whether AURA asks who it is each time it opens on this phone: a fingerprint, a face or the phone's
/// passcode, before the saved session is resumed. The person's own choice, off until they switch it on
/// in Settings > Account (docs/plans/simpler-app-screens_plan.md, decision 2026-12-30). Before, every
/// phone with a fingerprint set up was asked at each launch, with no way to stop it.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:local_auth/local_auth.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/aura_secure_storage.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The device's own check, behind a provider so tests can stand in for it.
final localAuthenticationProvider = Provider<LocalAuthentication>((ref) => LocalAuthentication());

/// Whether a check at launch is offered on this platform: phones only.
///
/// Not on the desktop apps (Windows, Linux, macOS), which resume straight away: the computer's own
/// account lock is the gate, as for any desktop app that keeps you signed in. Not in a browser
/// either, which has no fingerprint or face unlock.
bool appLockOffered({required TargetPlatform platform, required bool isWeb}) =>
    !isWeb && (platform == TargetPlatform.android || platform == TargetPlatform.iOS);

/// Kept with the saved session, so signing out, which clears all of it, ends the lock too: the next
/// account on this phone decides for itself.
const kAppLockKey = 'app_lock';

/// Reads the choice. False when it was never made or cannot be read.
Future<bool> readAppLock() async {
  try {
    return await auraSecureStorage.read(key: kAppLockKey) == 'on';
  } catch (_) {
    return false;
  }
}

/// Whether this phone can check who it is at all: a fingerprint, a face or a passcode is set up.
final appLockSupportedProvider = FutureProvider.autoDispose<bool>((ref) async {
  if (!appLockOffered(platform: defaultTargetPlatform, isWeb: kIsWeb)) return false;
  try {
    return await ref.read(localAuthenticationProvider).isDeviceSupported();
  } catch (_) {
    return false;
  }
});

class AppLock extends AsyncNotifier<bool> {
  @override
  Future<bool> build() => readAppLock();

  /// Switches the check on or off once the phone has confirmed who it is, so that somebody holding an
  /// unlocked phone cannot switch it off, and nobody switches on a check they cannot pass. False when
  /// it was not confirmed or not saved: the choice then stays as it was.
  Future<bool> choose(bool on, {required String reason}) async {
    if (!await confirmDeviceOwner(ref.read(localAuthenticationProvider), reason: reason)) return false;
    try {
      if (on) {
        await auraSecureStorage.write(key: kAppLockKey, value: 'on');
      } else {
        await auraSecureStorage.delete(key: kAppLockKey);
      }
    } catch (_) {
      return false;
    }
    if (ref.mounted) state = AsyncData(on);
    return true;
  }
}

final appLockProvider = AsyncNotifierProvider.autoDispose<AppLock, bool>(AppLock.new);

/// The phone's own prompt: fingerprint or face, or its passcode where neither is set up or read.
Future<bool> confirmDeviceOwner(LocalAuthentication auth, {required String reason}) async {
  try {
    return await auth.authenticate(
      localizedReason: reason,
      options: const AuthenticationOptions(stickyAuth: true),
    );
  } on PlatformException catch (e) {
    debugPrint('[AppLock] the phone could not check: ${e.code}');
    return false;
  } catch (_) {
    return false;
  }
}

/// Settings > Account: the switch. Nothing where the phone has no fingerprint, face or passcode.
class AppLockTile extends ConsumerWidget {
  const AppLockTile({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return Material(
      type: MaterialType.transparency,
      child: SwitchListTile(
        key: const Key('app-lock-switch'),
        secondary: const Icon(Icons.fingerprint),
        title: Text(l10n.accountLockTitle),
        subtitle: Text(l10n.accountLockSubtitle),
        value: ref.watch(appLockProvider).value ?? false,
        onChanged: (on) async {
          final changed = await ref.read(appLockProvider.notifier).choose(on, reason: l10n.accountLockReason);
          if (!changed && context.mounted) {
            AuraSnackbar.show(context, message: l10n.accountLockUnchanged, kind: AuraSnackbarKind.error);
          }
        },
      ),
    );
  }
}
