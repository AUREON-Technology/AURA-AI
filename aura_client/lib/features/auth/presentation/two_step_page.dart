// Two-step verification settings (SaaS P1-I, spec §5.1): an optional authenticator code on every
// sign-in, through Firebase multi-factor. Offered to everyone signed in: each person owns their
// personal workspace, so "Owners" is everyone. Nothing enforces it.

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../core/auth/identity_service.dart';
import '../../../core/auth/platform_login_support.dart';
import '../../../core/design_system/design_system.dart';
import '../../../core/network/aura_failure.dart';
import '../../../l10n/l10n.dart';
import '../../workspaces/presentation/workspace_providers.dart' show confirm;
import 'login_page.dart' show identityErrorText;
import 'account_on_web_notice.dart';

class TwoStepPage extends ConsumerStatefulWidget {
  const TwoStepPage({super.key, bool? isWeb}) : _isWeb = isWeb;

  /// Null means [kIsWeb]; tests pass a value.
  final bool? _isWeb;

  @override
  ConsumerState<TwoStepPage> createState() => _TwoStepPageState();
}

class _TwoStepPageState extends ConsumerState<TwoStepPage> {
  List<SecondFactor>? _factors;

  /// The secret being set up. Held only while this page is open; never stored or logged.
  TotpEnrollment? _enrolling;
  final _code = TextEditingController();
  bool _busy = false;
  String? _error;

  /// Set when the list of second factors could not be read: the page then says so with Retry,
  /// instead of spinning forever above the error (audit UX-08).
  bool _loadFailed = false;

  @override
  void initState() {
    super.initState();
    if (supportsNativeGoogleSignIn()) _load();
  }

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  bool get _isWeb => widget._isWeb ?? kIsWeb;

  IdentityService get _identity => ref.read(identityServiceProvider);

  Future<void> _load() async {
    if (_loadFailed) {
      setState(() {
        _loadFailed = false;
        _error = null;
      });
    }
    try {
      final factors = await _identity.secondFactors();
      if (mounted) setState(() => _factors = factors);
    } on IdentityError catch (e) {
      if (mounted) {
        setState(() {
          _loadFailed = _factors == null;
          _error = identityErrorText(e.kind, context.l10n);
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _loadFailed = _factors == null;
          _error = AuraFailure.from(e).message;
        });
      }
    }
  }

  Future<void> _run(Future<void> Function() action) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action();
    } on IdentityError catch (e) {
      if (!mounted) return;
      setState(() => _error = e.kind == IdentityErrorKind.wrongCode
          ? context.l10n.twoStepWrongCode
          : identityErrorText(e.kind, context.l10n));
    } catch (e) {
      if (mounted) setState(() => _error = AuraFailure.from(e).message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _start() => _run(() async {
        final enrollment = await _identity.startTotpEnrollment();
        if (mounted) setState(() => _enrolling = enrollment);
      });

  Future<void> _finish() => _run(() async {
        final l10n = context.l10n;
        await _identity.finishTotpEnrollment(_enrolling!, _code.text.trim());
        _code.clear();
        if (!mounted) return;
        setState(() => _enrolling = null);
        AuraSnackbar.show(context, message: l10n.twoStepEnabled, kind: AuraSnackbarKind.success);
        await _load();
      });

  /// No authenticator app installed (or none on this platform): say so and point at the key.
  Future<void> _openAuthenticator(String url) async {
    final l10n = context.l10n;
    bool opened;
    try {
      opened = await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
    } catch (_) {
      opened = false;
    }
    if (!opened && mounted) {
      AuraSnackbar.show(context, message: l10n.twoStepNoApp, kind: AuraSnackbarKind.info);
    }
  }

  Future<void> _turnOff(SecondFactor factor) async {
    final l10n = context.l10n;
    if (!await confirm(context, title: l10n.twoStepTitle, body: l10n.twoStepTurnOffConfirm,
        action: l10n.twoStepTurnOff, destructive: true)) {
      return;
    }
    await _run(() async {
      await _identity.removeSecondFactor(factor.uid);
      await _load();
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    if (!supportsNativeGoogleSignIn()) {
      return AccountOnWebNotice(title: l10n.twoStepTitle, path: '/two-step');
    }
    final verified = ref.watch(identityServiceProvider).current?.emailVerified ?? false;
    final factors = _factors;
    final children = <Widget>[Text(l10n.twoStepIntro), const SizedBox(height: AuraSpacing.lg)];
    if (!verified) {
      children.add(Text(l10n.twoStepVerifyEmailFirst, key: const Key('two-step-verify-email')));
    } else if (factors == null && _loadFailed) {
      children.add(Align(
        alignment: AlignmentDirectional.centerStart,
        child: AuraButton(
          key: const Key('two-step-retry'),
          label: l10n.retry,
          variant: AuraButtonVariant.secondary,
          onPressed: _load,
        ),
      ));
    } else if (factors == null) {
      children.add(const AuraSkeletonCard(key: Key('two-step-loading'), height: 72));
    } else if (factors.isNotEmpty) {
      children.add(Text(l10n.twoStepOn, key: const Key('two-step-on')));
      for (final factor in factors) {
        children.add(AuraListTile(
          icon: Icons.verified_user_outlined,
          // Firebase stores an English display name; the app's own words are shown instead.
          title: l10n.twoStepAuthenticatorApp,
          trailing: AuraButton(
            key: const Key('two-step-off'),
            label: l10n.twoStepTurnOff,
            variant: AuraButtonVariant.ghost,
            loading: _busy,
            onPressed: _busy ? null : () => _turnOff(factor),
          ),
        ));
      }
    } else if (_enrolling case final enrolling?) {
      children.addAll([
        // A desktop browser has no handler for `otpauth://` (and `launchUrl` can still report
        // success with a blank tab), so on the web the key is the way in, and the page says so
        // (audit W-14).
        Text(_isWeb ? l10n.twoStepEnterKeyWeb : l10n.twoStepScanOrEnter),
        const SizedBox(height: AuraSpacing.sm),
        AuraCard(
          child: Row(children: [
            Expanded(child: SelectableText(enrolling.secretKey, key: const Key('two-step-secret'))),
            IconButton(
              icon: const Icon(Icons.copy),
              tooltip: l10n.twoStepCopyKey,
              onPressed: () => Clipboard.setData(ClipboardData(text: enrolling.secretKey)),
            ),
          ]),
        ),
        const SizedBox(height: AuraSpacing.sm),
        if (!_isWeb) ...[
          AuraButton(
            key: const Key('two-step-open-app'),
            label: l10n.twoStepOpenApp,
            variant: AuraButtonVariant.secondary,
            onPressed: () => _openAuthenticator(enrolling.otpauthUrl),
          ),
          const SizedBox(height: AuraSpacing.md),
        ],
        AuraTextField(
          key: const Key('two-step-enroll-code'),
          controller: _code,
          label: l10n.twoStepCodeLabel,
          keyboardType: TextInputType.number,
          autofillHints: const [AutofillHints.oneTimeCode],
        ),
        const SizedBox(height: AuraSpacing.sm),
        AuraButton(key: const Key('two-step-enroll-verify'), label: l10n.twoStepVerify, loading: _busy, onPressed: _finish),
      ]);
    } else {
      children.add(AuraButton(key: const Key('two-step-setup'), label: l10n.twoStepSetUp, loading: _busy, onPressed: _start));
    }
    if (_error != null) {
      children.addAll([
        const SizedBox(height: AuraSpacing.md),
        Text(_error!, key: const Key('two-step-page-error'), style: TextStyle(color: Theme.of(context).colorScheme.error)),
      ]);
    }
    return Scaffold(
      appBar: AppBar(title: Text(l10n.twoStepTitle)),
      body: ListView(padding: const EdgeInsets.all(AuraSpacing.lg), children: children),
    );
  }
}
