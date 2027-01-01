// Settings > Connected apps > Computers (simpler app, step 4): every computer of the account once,
// whether it is online, stopping phone control, and signing it out. It takes the place of Remote
// Control's "Connected desktops" and of Desktop devices, which listed the same computer twice.
//
// The server says which sign-in belongs to which paired computer (`link_id` on `GET
// /auth/desktop/devices`). One it cannot place yet is listed under "Also signed in" rather than
// guessed at. Adding a computer is three steps on the page; the second makes a one-time key on
// request and shows it left to right with Copy.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/auth/desktop_devices_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/ai/engineer/host_status_client.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/features/engineering/presentation/web_daemon_notice.dart' show WebDaemonNotice;
import 'package:aura_client/l10n/l10n.dart';

/// Every desktop sign-in and background program on the account. Its failure is said on the page and
/// never hides the paired computers.
final desktopSignInsProvider = FutureProvider.autoDispose<List<DesktopDevice>>(
  (ref) => ref.read(desktopDevicesClientProvider).list(),
  retry: (_, _) => null,
);

class ComputersPage extends ConsumerStatefulWidget {
  const ComputersPage({super.key, this.pairPollInterval = const Duration(seconds: 3)});

  /// How often the key card asks whether the computer has typed it. A parameter for tests.
  final Duration pairPollInterval;

  @override
  ConsumerState<ComputersPage> createState() => _ComputersPageState();
}

class _ComputersPageState extends ConsumerState<ComputersPage> {
  final _addKey = GlobalKey();

  /// What a request is running for: a link id or a device id.
  final Set<String> _busy = {};

  Future<void> _refresh() async {
    ref.invalidate(desktopSignInsProvider);
    ref.invalidate(pairedComputersProvider);
    try {
      await ref.read(pairedComputersProvider.future);
    } catch (_) {
      // The page says it.
    }
  }

  Future<bool> _confirm({required String title, required String body, required String action, Key? key}) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text(title),
        content: Text(body),
        actions: [
          TextButton(onPressed: () => Navigator.of(dialogContext).pop(false), child: Text(context.l10n.cancel)),
          TextButton(
            key: key,
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: Text(action, style: TextStyle(color: AuraPalette.of(context).danger)),
          ),
        ],
      ),
    );
    return confirmed == true && mounted;
  }

  Future<void> _stop(PairedComputer computer) async {
    final l10n = context.l10n;
    final name = computer.name ?? l10n.engineerRcUnnamed;
    if (!await _confirm(
      title: l10n.computersStopTitle(name),
      body: l10n.computersStopBody,
      action: l10n.computersStop,
      key: const Key('confirm-disconnect'),
    )) {
      return;
    }
    setState(() => _busy.add(computer.linkId));
    try {
      await ref.read(hostDevicesRepositoryProvider).disconnect(computer.linkId);
      ref.invalidate(pairedComputersProvider);
      if (mounted) AuraSnackbar.show(context, message: l10n.computersStopped, kind: AuraSnackbarKind.success);
    } catch (e) {
      if (mounted) AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
    } finally {
      if (mounted) setState(() => _busy.remove(computer.linkId));
    }
  }

  /// Signs [signIns] out, and with [computer] ends its phone control too: a lost computer must not
  /// come back under control when somebody signs in on it.
  Future<void> _signOut(List<DesktopDevice> signIns, {PairedComputer? computer}) async {
    final l10n = context.l10n;
    final name = computer?.name ?? signIns.first.name ?? l10n.engineerRcUnnamed;
    if (!await _confirm(
      title: l10n.computersSignOutTitle(name),
      body: l10n.computersSignOutBody,
      action: l10n.computersSignOut,
      key: const Key('confirm-sign-out'),
    )) {
      return;
    }
    final busy = computer?.linkId ?? signIns.first.deviceId;
    setState(() => _busy.add(busy));
    try {
      final client = ref.read(desktopDevicesClientProvider);
      for (final device in signIns) {
        await client.revoke(device.deviceId);
      }
      if (computer != null) await ref.read(hostDevicesRepositoryProvider).disconnect(computer.linkId);
      if (mounted) {
        AuraSnackbar.show(context, message: l10n.computersSignedOut(name), kind: AuraSnackbarKind.success);
      }
    } catch (_) {
      if (mounted) {
        AuraSnackbar.show(context, message: l10n.computersSignOutFailed, kind: AuraSnackbarKind.error);
      }
    } finally {
      // Whatever went through is no longer listed, also when a later step failed.
      ref.invalidate(desktopSignInsProvider);
      ref.invalidate(pairedComputersProvider);
      if (mounted) setState(() => _busy.remove(busy));
    }
  }

  Future<void> _reconnect(PairedComputer computer) async {
    try {
      await ref.read(hostDevicesRepositoryProvider).reconnect(computer.linkId);
      ref.invalidate(pairedComputersProvider);
    } catch (e) {
      if (mounted) AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
    }
  }

  /// Whether the pairing step is showing a key: off until the person asks for one, since each key
  /// is a one-time grant the server counts.
  bool _pairing = false;

  void _pair() => setState(() => _pairing = true);

  void _closePairing() {
    setState(() => _pairing = false);
    ref.invalidate(pairedComputersProvider);
    ref.invalidate(desktopSignInsProvider);
  }

  void _showAdd() {
    final target = _addKey.currentContext;
    if (target != null) unawaited(Scrollable.ensureVisible(target, duration: AuraMotion.fast));
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final async = ref.watch(pairedComputersProvider);
    final signIns = ref.watch(desktopSignInsProvider);
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: palette.background,
        title: Text(l10n.computersTitle),
        actions: [
          IconButton(
            key: const Key('computers-add'),
            tooltip: l10n.computersAdd,
            icon: const Icon(Icons.add),
            onPressed: _showAdd,
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: async.when(
          loading: () => const AuraSkeletonList(key: Key('rc-loading'), rows: 3),
          error: (e, _) => AuraFailureView(
            failure: AuraFailure.from(e),
            onRetry: () => unawaited(_refresh()),
          ),
          data: (result) {
            final links = {for (final computer in result.computers) computer.linkId};
            final devices = signIns.value ?? const <DesktopDevice>[];
            final others = [for (final d in devices) if (!links.contains(d.linkId)) d];
            return ListView(
              key: const Key('engineer-remote-control'),
              padding: const EdgeInsets.all(AuraSpacing.lg),
              children: [
                if (!result.supported)
                  Text(l10n.engineerRcOldServer, key: const Key('rc-old-server'), style: text.bodyMedium)
                else if (result.computers.isEmpty && others.isEmpty)
                  Padding(
                    padding: const EdgeInsets.only(bottom: AuraSpacing.md),
                    child: AuraEmptyState(
                      key: const Key('rc-none'),
                      icon: Icons.desktop_windows_outlined,
                      title: l10n.computersNone,
                      message: l10n.computersNoneHint,
                    ),
                  ),
                for (final computer in result.computers) ...[
                  Builder(builder: (context) {
                    final its = [for (final d in devices) if (d.linkId == computer.linkId) d];
                    final busy = _busy.contains(computer.linkId);
                    return _ComputerCard(
                      computer: computer,
                      onStop: busy ? null : () => _stop(computer),
                      onSignOut: its.isEmpty ? null : (busy ? () {} : () => _signOut(its, computer: computer)),
                      onReconnect: () => _reconnect(computer),
                    );
                  }),
                  const SizedBox(height: AuraSpacing.sm),
                ],
                // `GET /host/status`: a daemon that holds a connection but did not answer. Unknown (loading,
                // failed, nothing connected) shows nothing rather than a guess.
                if (ref.watch(hostStatusProvider).value?.connectedButSilent ?? false)
                  Padding(
                    padding: const EdgeInsets.only(top: AuraSpacing.xs),
                    child: Text(
                      l10n.engineerRcSilent,
                      key: const Key('rc-silent'),
                      style: text.bodyMedium?.copyWith(color: palette.warning),
                    ),
                  ),
                if (signIns.hasError)
                  Padding(
                    padding: const EdgeInsets.only(top: AuraSpacing.sm),
                    child: Text(
                      l10n.computersSignInsFailed,
                      key: const Key('sign-ins-failed'),
                      style: text.bodySmall?.copyWith(color: palette.warning),
                    ),
                  ),
                if (others.isNotEmpty) ...[
                  const SizedBox(height: AuraSpacing.lg),
                  AuraSectionLabel(l10n.computersOther),
                  if (result.computers.isNotEmpty)
                    Padding(
                      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
                      child: Text(l10n.computersOtherHint, style: text.bodySmall),
                    ),
                  AuraCard(
                    padding: EdgeInsets.zero,
                    child: Column(
                      children: [
                        for (final (i, device) in others.indexed) ...[
                          if (i > 0) const Divider(height: 1),
                          _SignInTile(
                            device: device,
                            onSignOut: _busy.contains(device.deviceId) ? null : () => _signOut([device]),
                          ),
                        ],
                      ],
                    ),
                  ),
                ],
                if (result.supported) ...[
                  SizedBox(key: _addKey, height: AuraSpacing.xl),
                  _AddComputer(
                    showingKey: _pairing,
                    pollInterval: widget.pairPollInterval,
                    onStart: _pair,
                    onClose: _closePairing,
                  ),
                ],
              ],
            );
          },
        ),
      ),
    );
  }
}

class _ComputerCard extends StatelessWidget {
  const _ComputerCard({
    required this.computer,
    required this.onStop,
    required this.onSignOut,
    required this.onReconnect,
  });

  final PairedComputer computer;
  final VoidCallback? onStop;

  /// Null while no sign-in is known to be this computer's: there is nothing to sign out then.
  final VoidCallback? onSignOut;
  final VoidCallback onReconnect;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final seen = computer.lastSeen;
    final live = computer.online && !computer.idle;
    final status = computer.idle
        ? l10n.engineerRcIdle
        : computer.online
            ? l10n.engineerRcOnline
            : seen == null
                ? l10n.engineerRcOffline
                : '${l10n.engineerRcOffline} · ${l10n.engineerRcLastSeen(DateFormat.MMMd().add_jm().format(seen))}';
    final small = text.bodySmall;
    // The desktop's own switch is the last word: with it off nothing can start there.
    final off = computer.online && computer.remoteControl == false;
    final button = TextButton.styleFrom(padding: EdgeInsets.zero, visualDensity: VisualDensity.compact);
    return AuraCard(
      key: Key('computer-${computer.linkId}'),
      padding: const EdgeInsets.all(AuraSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Icon(Icons.desktop_windows_outlined, size: 24, color: palette.brandOnSurfaceText),
              const SizedBox(width: AuraSpacing.md),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(computer.name ?? l10n.engineerRcUnnamed, style: text.titleSmall),
                    Text(
                      status,
                      key: Key('status-${computer.linkId}'),
                      style: small?.copyWith(color: live ? palette.success : palette.textSecondary),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: AuraSpacing.sm),
          Text(
            off ? l10n.engineerRcRemoteOff : l10n.computersControlled,
            style: small?.copyWith(color: off ? palette.warning : palette.textSecondary),
          ),
          Wrap(
            spacing: AuraSpacing.lg,
            children: [
              if (computer.idle)
                TextButton(
                  key: Key('reconnect-${computer.linkId}'),
                  style: button,
                  onPressed: onReconnect,
                  child: Text(l10n.engineerRcReconnect),
                ),
              TextButton(
                key: Key('disconnect-${computer.linkId}'),
                style: button,
                onPressed: onStop,
                child: Text(l10n.computersStop),
              ),
              if (onSignOut != null)
                TextButton(
                  key: Key('sign-out-${computer.linkId}'),
                  style: button.merge(TextButton.styleFrom(foregroundColor: palette.danger)),
                  onPressed: onSignOut,
                  child: Text(l10n.computersSignOut),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

/// A sign-in the server cannot place on one of the computers above.
class _SignInTile extends StatelessWidget {
  const _SignInTile({required this.device, required this.onSignOut});

  final DesktopDevice device;
  final VoidCallback? onSignOut;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final created = device.createdAt;
    final what = [
      device.kind == 'daemon' ? l10n.computersKindHelper : l10n.computersKindApp,
      if (created != null) l10n.devicesPairedOn(MaterialLocalizations.of(context).formatShortDate(created.toLocal())),
    ].join(' · ');
    return Padding(
      key: Key('sign-in-${device.deviceId}'),
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(device.name ?? l10n.engineerRcUnnamed, style: Theme.of(context).textTheme.titleSmall),
                Text(what, style: Theme.of(context).textTheme.bodySmall),
              ],
            ),
          ),
          TextButton(
            key: Key('sign-out-${device.deviceId}'),
            style: TextButton.styleFrom(foregroundColor: AuraPalette.of(context).danger),
            onPressed: onSignOut,
            child: Text(l10n.computersSignOut),
          ),
        ],
      ),
    );
  }
}

/// "Add a computer": install, pair, allow. The pairing step makes its key only when asked.
class _AddComputer extends StatelessWidget {
  const _AddComputer({
    required this.showingKey,
    required this.pollInterval,
    required this.onStart,
    required this.onClose,
  });

  /// The live page to install the desktop app from, for a build that was not told where it is served.
  static const _liveInstaller = 'https://aura.aureon-ai.tech/desktop-ide/install';

  final bool showingKey;
  final Duration pollInterval;
  final VoidCallback onStart;
  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final text = Theme.of(context).textTheme;
    final own = WebDaemonNotice.installerUrl();
    final installer = own.isEmpty ? _liveInstaller : own;
    Widget step(String title, String hint, {Widget? trailing}) => Padding(
          padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg, vertical: AuraSpacing.md),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [Text(title, style: text.titleSmall), Text(hint, style: text.bodySmall)],
                ),
              ),
              ?trailing,
            ],
          ),
        );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        AuraSectionLabel(l10n.computersAdd),
        AuraCard(
          padding: EdgeInsets.zero,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              step(
                l10n.computersStepInstall,
                l10n.computersStepInstallHint,
                trailing: IconButton(
                  key: const Key('copy-installer'),
                  tooltip: l10n.computersCopyLink,
                  icon: const Icon(Icons.copy_outlined, size: 20),
                  onPressed: () {
                    unawaited(Clipboard.setData(ClipboardData(text: installer)));
                    AuraSnackbar.show(context, message: l10n.commonCopied, kind: AuraSnackbarKind.success);
                  },
                ),
              ),
              const Divider(height: 1),
              _PairCard(showing: showingKey, pollInterval: pollInterval, onStart: onStart, onClose: onClose),
              const Divider(height: 1),
              step(l10n.computersStepAllow, l10n.computersStepAllowHint),
            ],
          ),
        ),
      ],
    );
  }
}

/// The pairing step, on the page and not in a dialog. Asks for a one-time key only when the
/// person taps, shows it left to right (it is typed at a computer, whatever the app language) with a
/// Copy button, asks the server every few seconds whether a computer has typed it, and says so in
/// words when it has or the key ran out.
class _PairCard extends StatelessWidget {
  const _PairCard({required this.showing, required this.pollInterval, required this.onStart, required this.onClose});

  final bool showing;
  final Duration pollInterval;
  final VoidCallback onStart;
  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final text = Theme.of(context).textTheme;
    final palette = AuraPalette.of(context);
    return Padding(
      key: const Key('pair-card'),
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg, vertical: AuraSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(l10n.computersStepPair, style: text.titleSmall),
          const SizedBox(height: AuraSpacing.xs),
          if (!showing) ...[
            Text(l10n.engineerRcKeyHelp, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
            const SizedBox(height: AuraSpacing.md),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: OutlinedButton.icon(
                key: const Key('pair-desktop'),
                onPressed: onStart,
                icon: const Icon(Icons.add_link),
                label: Text(l10n.codeGetPairCode),
              ),
            ),
          ] else
            _PairKey(pollInterval: pollInterval, onClose: onClose),
        ],
      ),
    );
  }
}

class _PairKey extends ConsumerStatefulWidget {
  const _PairKey({required this.pollInterval, required this.onClose});

  final Duration pollInterval;
  final VoidCallback onClose;

  @override
  ConsumerState<_PairKey> createState() => _PairKeyState();
}

class _PairKeyState extends ConsumerState<_PairKey> {
  PairingKey? _key;
  PairingProgress? _progress;
  bool _failed = false;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    unawaited(_make());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _make() async {
    _timer?.cancel();
    setState(() {
      _key = null;
      _progress = null;
      _failed = false;
    });
    try {
      final key = await ref.read(hostDevicesRepositoryProvider).createKey();
      if (!mounted) return;
      setState(() => _key = key);
      _timer = Timer.periodic(widget.pollInterval, (_) => unawaited(_poll(key)));
    } catch (_) {
      if (mounted) setState(() => _failed = true);
    }
  }

  Future<void> _poll(PairingKey key) async {
    try {
      final progress = await ref.read(hostDevicesRepositoryProvider).pairingProgress(key.pairingId);
      if (!mounted) return;
      if (progress.state != PairingState.pending) _timer?.cancel();
      setState(() => _progress = progress);
      if (progress.state == PairingState.linked) ref.invalidate(pairedComputersProvider);
    } catch (_) {
      // A missed poll is retried on the next tick.
    }
  }

  /// `XXXX-XXXX-XXXX`: the twelve characters in groups of four, easier to read aloud and type.
  static String _shown(String key) {
    final plain = key.replaceAll('-', '');
    return plain.length == 12
        ? '${plain.substring(0, 4)}-${plain.substring(4, 8)}-${plain.substring(8)}'
        : key;
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final key = _key;
    final state = _progress?.state;
    final secondary = text.bodySmall?.copyWith(color: palette.textSecondary);
    final close = TextButton(key: const Key('pair-close'), onPressed: widget.onClose, child: Text(l10n.cancel));
    final List<Widget> children;
    if (_failed) {
      children = [
        Text(l10n.engineerRcKeyFailed, key: const Key('pair-failed'), style: text.bodyMedium),
        Wrap(children: [TextButton(key: const Key('pair-new-key'), onPressed: _make, child: Text(l10n.engineerRcKeyNew)), close]),
      ];
    } else if (key == null) {
      children = const [
        Padding(padding: EdgeInsets.symmetric(vertical: AuraSpacing.sm), child: AuraSkeleton(key: Key('pair-loading'), height: 56)),
      ];
    } else if (state == PairingState.linked) {
      children = [
        Text(
          l10n.engineerRcKeyLinked(_progress?.desktopName ?? l10n.engineerRcUnnamed),
          key: const Key('pair-linked'),
          style: text.bodyMedium?.copyWith(color: palette.success, fontWeight: FontWeight.w600),
        ),
        Align(alignment: AlignmentDirectional.centerEnd, child: TextButton(key: const Key('pair-done'), onPressed: widget.onClose, child: Text(l10n.commonDone))),
      ];
    } else if (state == PairingState.expired) {
      children = [
        Text(l10n.engineerRcKeyExpired, key: const Key('pair-expired'), style: text.bodyMedium?.copyWith(color: palette.warning)),
        Wrap(children: [TextButton(key: const Key('pair-new-key'), onPressed: _make, child: Text(l10n.engineerRcKeyNew)), close]),
      ];
    } else {
      final shown = _shown(key.key);
      children = [
        Text(l10n.engineerRcKeyHelp, style: secondary),
        const SizedBox(height: AuraSpacing.md),
        Container(
          padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.lg, AuraSpacing.sm, AuraSpacing.xs, AuraSpacing.sm),
          decoration: BoxDecoration(
            color: palette.background,
            borderRadius: BorderRadius.circular(AuraRadius.md),
            border: Border.all(color: palette.border),
          ),
          child: Row(
            children: [
              Expanded(
                // A key is typed at a computer, character by character: always left to right.
                child: LtrContent(
                  key: const Key('pair-key-ltr'),
                  child: FittedBox(
                    fit: BoxFit.scaleDown,
                    alignment: AlignmentDirectional.centerStart,
                    child: SelectableText(
                      shown,
                      key: const Key('pair-key'),
                      style: AuraTypography.code(palette, fontSize: 26).copyWith(fontWeight: FontWeight.w600, letterSpacing: 2),
                    ),
                  ),
                ),
              ),
              IconButton(
                key: const Key('pair-copy'),
                tooltip: l10n.codeCopyPairCode,
                icon: Icon(Icons.copy_outlined, size: 20, color: palette.textSecondary),
                onPressed: () {
                  unawaited(Clipboard.setData(ClipboardData(text: shown)));
                  AuraSnackbar.show(context, message: l10n.commonCopied, kind: AuraSnackbarKind.success);
                },
              ),
            ],
          ),
        ),
        const SizedBox(height: AuraSpacing.sm),
        Text(l10n.engineerRcKeyExpires, style: secondary),
        Align(alignment: AlignmentDirectional.centerEnd, child: close),
      ];
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: children);
  }
}
