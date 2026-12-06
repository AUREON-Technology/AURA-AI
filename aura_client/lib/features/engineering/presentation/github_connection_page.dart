import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart' show Clipboard, ClipboardData;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/platform/pending_window.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/github_integration_repository.dart';

/// Lets the signed-in user connect (or disconnect) their own GitHub account for the engineer
/// agent's GitHub tools, as an alternative to a deployment-wide admin PAT
/// (`AURA_GITHUB_TOKEN`) an operator might otherwise have to configure. Connecting opens
/// GitHub's authorization page in the system browser; GitHub redirects back to the *backend*
/// (not this app) to finish the exchange. There is no deep link back into the app (no custom URL
/// scheme is registered), so once Connect has opened GitHub this page waits: it checks again
/// whenever the app comes back to the foreground, and every few seconds for a while, and says
/// so as soon as the account is linked (audit E8). Pull to refresh still works.
class GithubConnectionPage extends ConsumerWidget {
  const GithubConnectionPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final statusAsync = ref.watch(githubConnectionStatusProvider);

    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: palette.background,
        title: Text(context.l10n.settingsGithubTitle),
      ),
      body: RefreshIndicator(
        onRefresh: () => ref.refresh(githubConnectionStatusProvider.future),
        child: statusAsync.when(
          data: (status) => _StatusView(status: status),
          loading: () => const Center(child: CircularProgressIndicator()),
          error: (err, _) => ListView(
            children: [
              AuraFailureView(
                failure: AuraFailure.from(err),
                onRetry: () => ref.invalidate(githubConnectionStatusProvider),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// What Connect managed: [opened] says a browser window now shows GitHub; [url] is the address
/// that was fetched, kept so the page can offer it as a link when [opened] is false.
typedef GithubLaunch = ({bool opened, String? url});

/// Fetches GitHub's authorization URL and opens it in the system browser (a new tab on the web). A
/// seam: a widget test cannot open a browser.
///
/// Call it synchronously from the click handler. On the web the window is opened first, blank, and
/// pointed at GitHub once the URL arrives: `window.open` after an `await` is outside the click's
/// permission (Safari blocks it; a slow network outlasts Chrome's few seconds), so opening after
/// the fetch is what made Connect do nothing (audit W-14). When even that is refused the URL is
/// still returned so the page can show it.
final githubAuthorizeLauncherProvider = Provider<Future<GithubLaunch> Function()>((ref) => () async {
      final pending = openPendingWindow();
      final String authorizeUrl;
      try {
        authorizeUrl = await fetchGithubAuthorizeUrl(ref.read(auraApiClientProvider));
      } catch (_) {
        pending?.close();
        rethrow;
      }
      if (pending != null && pending.navigate(authorizeUrl)) {
        return (opened: true, url: authorizeUrl);
      }
      pending?.close();
      bool opened;
      try {
        opened = await launchUrl(Uri.parse(authorizeUrl), mode: LaunchMode.externalApplication);
      } catch (_) {
        opened = false;
      }
      return (opened: opened, url: authorizeUrl);
    });

/// How long the page keeps checking on its own after Connect, and how often.
const githubConnectWaitFor = Duration(minutes: 5);
const githubConnectPollEvery = Duration(seconds: 3);

class _StatusView extends ConsumerStatefulWidget {
  const _StatusView({required this.status});

  final GithubConnectionStatus status;

  @override
  ConsumerState<_StatusView> createState() => _StatusViewState();
}

class _StatusViewState extends ConsumerState<_StatusView> {
  bool _busy = false;

  /// Connect opened GitHub and the account is not linked yet.
  bool _waiting = false;

  /// GitHub's address when the browser would not open it: shown as a link to open or copy.
  String? _manualUrl;
  Timer? _poll;
  AppLifecycleListener? _lifecycle;

  void _check() => ref.invalidate(githubConnectionStatusProvider);

  void _startWaiting() {
    _stopWaiting();
    // Counted in ticks, not wall-clock time, so it is the same under a test's fake clock.
    final ticks = githubConnectWaitFor.inMilliseconds ~/ githubConnectPollEvery.inMilliseconds;
    _poll = Timer.periodic(githubConnectPollEvery, (timer) {
      if (timer.tick > ticks) {
        // Still offered by "Check now" and pull to refresh; no need to poll for ever.
        _poll?.cancel();
        _poll = null;
        return;
      }
      _check();
    });
    // Back from the browser: the most likely moment the account was just linked.
    _lifecycle = AppLifecycleListener(onResume: _check);
    setState(() => _waiting = true);
  }

  void _stopWaiting() {
    _poll?.cancel();
    _poll = null;
    _lifecycle?.dispose();
    _lifecycle = null;
    _waiting = false;
  }

  @override
  void didUpdateWidget(covariant _StatusView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (_waiting && widget.status.connected && !oldWidget.status.connected) {
      _stopWaiting();
      final login = widget.status.githubLogin;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        AuraSnackbar.show(
          context,
          message: login == null
              ? context.l10n.engineeringGithubConnectedUnknown
              : context.l10n.engineeringGithubConnectedAs(login),
          kind: AuraSnackbarKind.success,
        );
      });
    }
  }

  @override
  void dispose() {
    _stopWaiting();
    super.dispose();
  }

  Future<void> _connect() async {
    // The launcher runs synchronously up to its first await, which is where the browser window is
    // opened: nothing may come before this call (not even `await`).
    final launch = ref.read(githubAuthorizeLauncherProvider)();
    setState(() {
      _busy = true;
      _manualUrl = null;
    });
    try {
      final (:opened, :url) = await launch;
      if (!mounted) return;
      if (opened) {
        _startWaiting();
      } else {
        // No window could be opened, but the address is known: say so and show it, rather than a
        // dead end.
        setState(() => _manualUrl = url);
        AuraSnackbar.show(
          context,
          message: context.l10n.engineeringGithubBrowserFailed,
          kind: AuraSnackbarKind.error,
        );
      }
    } catch (e) {
      if (mounted) {
        AuraSnackbar.show(context, message: AuraFailure.from(e).title, kind: AuraSnackbarKind.error);
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _disconnect() async {
    setState(() => _busy = true);
    try {
      await disconnectGithub(ref.read(auraApiClientProvider));
      ref.invalidate(githubConnectionStatusProvider);
      if (mounted) {
        AuraSnackbar.show(context, message: context.l10n.engineeringGithubDisconnected, kind: AuraSnackbarKind.success);
      }
    } catch (e) {
      if (mounted) {
        AuraSnackbar.show(context, message: AuraFailure.from(e).title, kind: AuraSnackbarKind.error);
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final status = widget.status;

    return ListView(
      padding: const EdgeInsets.all(AuraSpacing.md),
      children: [
        AuraCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Icon(
                    status.connected ? Icons.check_circle : Icons.link_off,
                    color: status.connected ? palette.success : palette.textSecondary,
                  ),
                  const SizedBox(width: AuraSpacing.sm),
                  Expanded(
                    child: Text(
                      status.connected
                          ? (status.githubLogin == null
                              ? context.l10n.engineeringGithubConnectedUnknown
                              : context.l10n.engineeringGithubConnectedAs(status.githubLogin!))
                          : context.l10n.engineeringGithubNotConnected,
                      style: Theme.of(context).textTheme.titleSmall,
                    ),
                  ),
                ],
              ),
              if (status.connected && status.connectedAt != null) ...[
                const SizedBox(height: AuraSpacing.xs),
                Text(
                  context.l10n.engineeringGithubConnectedAt(DateFormat.yMMMd().add_jm().format(status.connectedAt!)),
                  style: TextStyle(fontSize: 12, color: palette.textSecondary),
                ),
              ],
              const SizedBox(height: AuraSpacing.md),
              Text(
                status.connected
                    ? context.l10n.engineeringGithubConnectedBody
                    : context.l10n.engineeringGithubDisconnectedBody,
                style: TextStyle(color: palette.textSecondary),
              ),
              if (_waiting && !status.connected) ...[
                const SizedBox(height: AuraSpacing.md),
                Row(
                  key: const Key('github-waiting'),
                  children: [
                    const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
                    const SizedBox(width: AuraSpacing.sm),
                    Expanded(
                      child: Text(
                        context.l10n.engineeringGithubWaiting,
                        style: TextStyle(fontSize: 13, color: palette.textSecondary),
                      ),
                    ),
                    TextButton(
                      key: const Key('github-check-now'),
                      onPressed: _check,
                      child: Text(context.l10n.engineeringGithubCheckNow),
                    ),
                  ],
                ),
              ],
              if (_manualUrl case final url? when !status.connected) ...[
                const SizedBox(height: AuraSpacing.md),
                Text(
                  context.l10n.engineeringGithubLinkHint,
                  style: TextStyle(fontSize: 13, color: palette.textSecondary),
                ),
                const SizedBox(height: AuraSpacing.xs),
                SelectableText(url, key: const Key('github-manual-url'), style: const TextStyle(fontSize: 12)),
                Row(children: [
                  TextButton.icon(
                    key: const Key('github-open-link'),
                    icon: const Icon(Icons.open_in_new, size: 16),
                    label: Text(context.l10n.engineeringGithubOpenLink),
                    // A real click, so the browser allows the window; and the page keeps waiting.
                    onPressed: () async {
                      bool opened;
                      try {
                        opened = await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
                      } catch (_) {
                        opened = false;
                      }
                      if (opened && mounted) _startWaiting();
                    },
                  ),
                  TextButton.icon(
                    key: const Key('github-copy-link'),
                    icon: const Icon(Icons.copy, size: 16),
                    label: Text(context.l10n.engineeringGithubCopyLink),
                    onPressed: () async {
                      final copied = context.l10n.engineeringGithubLinkCopied;
                      await Clipboard.setData(ClipboardData(text: url));
                      if (!mounted) return;
                      AuraSnackbar.show(this.context, message: copied, kind: AuraSnackbarKind.success);
                      _startWaiting();
                    },
                  ),
                ]),
              ],
              const SizedBox(height: AuraSpacing.lg),
              AuraButton(
                label: status.connected ? context.l10n.engineeringGithubDisconnect : context.l10n.engineeringGithubConnect,
                variant: status.connected
                    ? AuraButtonVariant.destructive
                    : AuraButtonVariant.primary,
                icon: status.connected ? Icons.link_off : Icons.link,
                loading: _busy,
                expand: true,
                onPressed: _busy ? null : (status.connected ? _disconnect : _connect),
              ),
            ],
          ),
        ),
      ],
    );
  }
}
