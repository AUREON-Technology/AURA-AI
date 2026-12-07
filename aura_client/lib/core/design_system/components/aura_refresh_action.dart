import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../../../l10n/l10n.dart';

/// Whether a list should offer a visible refresh button. Pull-to-refresh needs a finger: Flutter's
/// default scroll behaviour does not let a mouse drag a list, and a wheel does not overscroll, so
/// in a desktop browser or a desktop app a list that refreshes only by pulling cannot be refreshed
/// at all. The browser build and the desktop platforms get the button; phones and tablets keep the
/// gesture alone.
///
/// [isWeb] and [platform] are parameters only so a test can ask another build's answer.
bool refreshButtonWanted({bool isWeb = kIsWeb, TargetPlatform? platform}) {
  if (isWeb) return true;
  return switch (platform ?? defaultTargetPlatform) {
    TargetPlatform.macOS || TargetPlatform.windows || TargetPlatform.linux => true,
    TargetPlatform.android || TargetPlatform.iOS || TargetPlatform.fuchsia => false,
  };
}

/// An app-bar button that runs a list's refresh, for a mouse and a keyboard (it takes focus, and
/// Enter and Space press it). It shows a spinner while the refresh runs, and renders nothing where
/// [refreshButtonWanted] is false, so it can be listed in `actions` unconditionally.
class AuraRefreshAction extends StatefulWidget {
  const AuraRefreshAction({super.key, required this.onRefresh, bool? show, this.isWeb = kIsWeb})
      : _show = show;

  final Future<void> Function() onRefresh;
  final bool isWeb;
  final bool? _show;

  @override
  State<AuraRefreshAction> createState() => _AuraRefreshActionState();
}

class _AuraRefreshActionState extends State<AuraRefreshAction> {
  bool _running = false;

  Future<void> _run() async {
    if (_running) return;
    setState(() => _running = true);
    try {
      await widget.onRefresh();
    } catch (_) {
      // A failed reload shows in the list itself, which offers its own retry.
    } finally {
      if (mounted) setState(() => _running = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (!(widget._show ?? refreshButtonWanted(isWeb: widget.isWeb))) return const SizedBox.shrink();
    return IconButton(
      key: const ValueKey('aura-refresh'),
      tooltip: context.l10n.refresh,
      onPressed: _running ? null : _run,
      icon: _running
          ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
          : const Icon(Icons.refresh),
    );
  }
}
