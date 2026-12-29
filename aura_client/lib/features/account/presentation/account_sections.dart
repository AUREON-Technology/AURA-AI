// The person's own account on this server, as three sections the existing pages embed (audit C7):
//
//   AccountDetailsCard      Profile page   GET/PATCH /me, POST /me/password
//   ModelPreferencesSection Engine status  GET/PUT/DELETE /me/model-settings, GET /models
//   AccountUsageCard        Usage page     GET /me/usage, GET /me/usage/history
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/account/password_reauth.dart';
import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/platform/save_download.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/l10n/l10n.dart';

// ---------------------------------------------------------------------------------------------
// Profile and password

/// Whether this account signs in with a password, so there is one to change. An account that
/// uses only Google or Apple is offered "Sign-in methods" instead (the server would answer 409).
final accountHasPasswordProvider = Provider.autoDispose<bool>(
  (ref) => ref.watch(identityServiceProvider).linkedProviders().contains('password'),
);

/// Each language in its own name, whatever the app's language (as the Appearance picker does).
const _nativeNames = {'en': 'English', 'ar': 'العربية'};

/// In place of the details while the server cannot verify this phone (the notice at the top of the
/// app has "Try again").
class _DetailsWaitForDevice extends StatelessWidget {
  const _DetailsWaitForDevice();

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    return Column(
      key: const Key('account-details-device-unverified'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(l10n.accountDetailsWaitTitle, style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: AuraSpacing.xs),
        Text(
          l10n.accountDetailsWaitBody,
          style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
        ),
      ],
    );
  }
}

class AccountDetailsCard extends ConsumerStatefulWidget {
  const AccountDetailsCard({super.key});

  @override
  ConsumerState<AccountDetailsCard> createState() => _AccountDetailsCardState();
}

class _AccountDetailsCardState extends ConsumerState<AccountDetailsCard> {
  final _name = TextEditingController();
  final _zone = TextEditingController();
  String _language = 'en';
  AccountProfile? _loaded;
  bool _saving = false;
  String? _zoneError;

  @override
  void dispose() {
    _name.dispose();
    _zone.dispose();
    super.dispose();
  }

  void _fill(AccountProfile profile) {
    if (identical(_loaded, profile)) return;
    _loaded = profile;
    _name.text = profile.displayName;
    _zone.text = profile.timezone ?? '';
    _language = profile.language == 'ar' ? 'ar' : 'en';
  }

  Future<void> _save(AccountProfile current) async {
    final l10n = context.l10n;
    final name = _name.text.trim();
    final zone = _zone.text.trim();
    setState(() {
      _saving = true;
      _zoneError = null;
    });
    try {
      final updated = await ref.read(accountClientProvider).updateProfile(
            displayName: name != current.displayName ? name : null,
            language: _language != current.language ? _language : null,
            timezone: zone.isNotEmpty && zone != current.timezone ? zone : null,
          );
      if (!mounted) return;
      _loaded = updated;
      ref.invalidate(accountProfileProvider);
      AuraSnackbar.show(context, message: l10n.accountSaved, kind: AuraSnackbarKind.success);
    } on AuraApiError catch (e) {
      if (!mounted) return;
      // The server names the field in `field`, which the error envelope does not keep; the one
      // free-text field this form sends that the server can refuse is the time zone.
      if (e.error == 'invalid_field' && zone.isNotEmpty && zone != current.timezone) {
        setState(() => _zoneError = l10n.accountInvalidTimezone);
      } else {
        AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final profile = ref.watch(accountProfileProvider);
    final hasPassword = ref.watch(accountHasPasswordProvider);
    return AuraCard(
      key: const Key('account-details'),
      child: profile.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) {
          final failure = AuraFailure.from(e);
          // Said in full: the one-line form drops the part that says signing out will not help.
          if (failure.kind == AuraFailureKind.deviceUnverified) return const _DetailsWaitForDevice();
          return AuraFailureView(
            failure: failure,
            compact: true,
            onRetry: () => ref.invalidate(accountProfileProvider),
          );
        },
        data: (p) {
          _fill(p);
          final unchanged = _name.text.trim() == p.displayName &&
              _language == p.language &&
              (_zone.text.trim().isEmpty || _zone.text.trim() == p.timezone);
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(l10n.accountDetailsTitle, style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: AuraSpacing.xs),
              Text(l10n.accountRoleLabel(p.role), style: TextStyle(fontSize: 12, color: palette.textSecondary)),
              const SizedBox(height: AuraSpacing.md),
              AuraTextField(
                key: const Key('account-display-name'),
                controller: _name,
                label: l10n.accountDisplayNameLabel,
                maxLength: 200,
                onChanged: (_) => setState(() {}),
              ),
              const SizedBox(height: AuraSpacing.sm),
              DropdownButtonFormField<String>(
                key: const Key('account-language'),
                initialValue: _language,
                decoration: InputDecoration(labelText: l10n.accountLanguageLabel),
                items: [
                  DropdownMenuItem(value: 'en', child: Text(_nativeNames['en']!)),
                  DropdownMenuItem(value: 'ar', child: Text(_nativeNames['ar']!)),
                ],
                onChanged: (v) => setState(() => _language = v ?? _language),
              ),
              const SizedBox(height: AuraSpacing.sm),
              AuraTextField(
                key: const Key('account-timezone'),
                controller: _zone,
                label: l10n.accountTimezoneLabel,
                hintText: l10n.accountTimezoneHint,
                errorText: _zoneError,
                onChanged: (_) => setState(() => _zoneError = null),
              ),
              const SizedBox(height: AuraSpacing.md),
              Wrap(
                spacing: AuraSpacing.sm,
                runSpacing: AuraSpacing.sm,
                children: [
                  AuraButton(
                    key: const Key('account-save'),
                    label: l10n.accountSave,
                    loading: _saving,
                    onPressed: _saving || unchanged ? null : () => _save(p),
                  ),
                  if (hasPassword)
                    AuraButton(
                      key: const Key('account-change-password'),
                      label: l10n.accountChangePassword,
                      icon: Icons.lock_reset,
                      variant: AuraButtonVariant.secondary,
                      onPressed: () => showDialog<void>(
                        context: context,
                        useRootNavigator: true,
                        builder: (_) => const ChangePasswordDialog(),
                      ),
                    ),
                ],
              ),
            ],
          );
        },
      ),
    );
  }
}

/// The password rules of the platform's own policy (`SecurityPolicy`), checked here so a person
/// learns them before a round trip. The server checks again and is the authority.
bool passwordMeetsPolicy(String p) =>
    p.length >= 12 &&
    p.contains(RegExp(r'[A-Z]')) &&
    p.contains(RegExp(r'[a-z]')) &&
    p.contains(RegExp(r'[0-9]')) &&
    p.contains(RegExp(r'[^A-Za-z0-9]'));

class ChangePasswordDialog extends ConsumerStatefulWidget {
  const ChangePasswordDialog({super.key});

  @override
  ConsumerState<ChangePasswordDialog> createState() => _ChangePasswordDialogState();
}

class _ChangePasswordDialogState extends ConsumerState<ChangePasswordDialog> {
  final _current = TextEditingController();
  final _next = TextEditingController();
  final _confirm = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _current.dispose();
    _next.dispose();
    _confirm.dispose();
    super.dispose();
  }

  String _messageFor(Object error) {
    final l10n = context.l10n;
    if (error is IdentityError) {
      return switch (error.kind) {
        IdentityErrorKind.wrongCredentials => l10n.accountPasswordWrongCurrent,
        IdentityErrorKind.network => AuraFailure.from(AuraApiError.unreachable(error)).message,
        _ => l10n.accountPasswordFailed,
      };
    }
    if (error is AuraApiError) {
      return switch (error.error) {
        'weak_password' => l10n.accountPasswordWeak,
        'reauth_required' => l10n.accountPasswordWrongCurrent,
        'password_not_enabled' => l10n.accountPasswordNotEnabled,
        'password_change_unavailable' => l10n.accountPasswordUnavailable,
        _ when error.statusCode == 429 => l10n.accountPasswordTooMany,
        _ => l10n.accountPasswordFailed,
      };
    }
    return l10n.accountPasswordFailed;
  }

  Future<void> _submit() async {
    final l10n = context.l10n;
    if (_next.text != _confirm.text) {
      setState(() => _error = l10n.accountPasswordMismatch);
      return;
    }
    if (!passwordMeetsPolicy(_next.text)) {
      setState(() => _error = l10n.accountPasswordWeak);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final messenger = ScaffoldMessenger.of(context);
    final palette = AuraPalette.of(context);
    final router = GoRouter.maybeOf(context);
    final navigator = Navigator.of(context);
    try {
      final token = await ref.read(freshPasswordTokenProvider)(_current.text);
      await ref.read(accountClientProvider).changePassword(newPassword: _next.text, freshIdToken: token);
    } catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = _messageFor(e);
        });
      }
      return;
    }
    // The server revoked every session of the account, this one included: sign out here too.
    navigator.pop();
    AuraSnackbar.showOn(messenger, palette: palette, message: l10n.accountPasswordChanged, kind: AuraSnackbarKind.success);
    await ref.read(authProvider.notifier).signOut();
    router?.go('/login');
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return AlertDialog(
      title: Text(l10n.accountChangePassword),
      content: SizedBox(
        width: 380,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            AuraTextField(
              key: const Key('password-current'),
              controller: _current,
              onChanged: (_) => setState(() => _error = null),
              label: l10n.accountPasswordCurrent,
              obscureText: true,
              autofillHints: const [AutofillHints.password],
            ),
            const SizedBox(height: AuraSpacing.sm),
            AuraTextField(
              key: const Key('password-new'),
              controller: _next,
              onChanged: (_) => setState(() => _error = null),
              label: l10n.accountPasswordNew,
              obscureText: true,
              autofillHints: const [AutofillHints.newPassword],
            ),
            const SizedBox(height: AuraSpacing.sm),
            AuraTextField(
              key: const Key('password-confirm'),
              controller: _confirm,
              onChanged: (_) => setState(() => _error = null),
              label: l10n.accountPasswordConfirm,
              obscureText: true,
              autofillHints: const [AutofillHints.newPassword],
            ),
            const SizedBox(height: AuraSpacing.sm),
            Text(l10n.accountPasswordRules, style: Theme.of(context).textTheme.bodySmall),
            if (_error != null) ...[
              const SizedBox(height: AuraSpacing.sm),
              Text(
                _error!,
                key: const Key('password-error'),
                style: TextStyle(color: AuraPalette.of(context).danger, fontSize: 13),
              ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _busy ? null : () => Navigator.of(context).pop(),
          child: Text(l10n.cancel),
        ),
        AuraButton(
          key: const Key('password-submit'),
          label: l10n.accountChangePassword,
          loading: _busy,
          onPressed: _busy || _current.text.isEmpty && _next.text.isEmpty ? null : _submit,
        ),
      ],
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Download my data

/// How the bundle is saved. A seam: a widget test cannot open a save dialog or a browser download.
typedef SaveDownload = Future<bool> Function({required String fileName, required Uint8List bytes, String? dialogTitle});

final saveDownloadProvider = Provider<SaveDownload>((ref) => saveDownload);

class AccountDataCard extends ConsumerStatefulWidget {
  const AccountDataCard({super.key});

  @override
  ConsumerState<AccountDataCard> createState() => _AccountDataCardState();
}

class _AccountDataCardState extends ConsumerState<AccountDataCard> {
  bool _busy = false;

  Future<void> _download() async {
    final l10n = context.l10n;
    setState(() => _busy = true);
    try {
      final bundle = await ref.read(accountClientProvider).exportMyData();
      final saved = await ref.read(saveDownloadProvider)(
        fileName: bundle.fileName,
        bytes: bundle.bytes,
        dialogTitle: l10n.accountDataDownload,
      );
      if (saved && mounted) {
        AuraSnackbar.show(context, message: l10n.accountDataSaved(bundle.fileName), kind: AuraSnackbarKind.success);
      }
    } catch (e) {
      if (!mounted) return;
      final message = e is AuraApiError && e.statusCode == 429 ? l10n.accountDataTooSoon : AuraFailure.from(e).message;
      AuraSnackbar.show(context, message: message, kind: AuraSnackbarKind.error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return AuraCard(
      key: const Key('account-data'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(l10n.accountDataTitle, style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: AuraSpacing.xs),
          Text(l10n.accountDataExplainer, style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: AuraSpacing.md),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: AuraButton(
              key: const Key('account-data-download'),
              label: l10n.accountDataDownload,
              icon: Icons.download,
              loading: _busy,
              onPressed: _busy ? null : _download,
            ),
          ),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Model preferences

String routingPolicyLabel(BuildContext context, String policy) {
  final l10n = context.l10n;
  return switch (policy) {
    'local_first' => l10n.modelPolicyLocalFirst,
    'cheapest' => l10n.modelPolicyCheapest,
    'fastest' => l10n.modelPolicyFastest,
    'quality_first' => l10n.modelPolicyQualityFirst,
    'balanced' => l10n.modelPolicyBalanced,
    _ => policy,
  };
}

/// When a model is back, as a person reads it: "2:00 AM", with the day when that is not today.
String modelBackAt(BuildContext context, DateTime at, {DateTime? now}) {
  final local = at.toLocal();
  final today = (now ?? DateTime.now()).toLocal();
  final words = MaterialLocalizations.of(context);
  final time = words.formatTimeOfDay(TimeOfDay.fromDateTime(local));
  final sameDay = local.year == today.year && local.month == today.month && local.day == today.day;
  return sameDay ? time : '${words.formatShortMonthDay(local)}, $time';
}

/// One line about a model: who makes and runs it, what it is good for, and whether it may use the
/// person's documents. What stops it right now comes first and replaces the rest.
String catalogModelLine(BuildContext context, CatalogModel m) {
  final l10n = context.l10n;
  final who = switch ((m.maker, m.hostedBy)) {
    (final maker?, final host?) => l10n.chatModelByOn(maker, host),
    (final maker?, null) => l10n.chatModelBy(maker),
    (null, final host?) => l10n.chatModelOn(host),
    _ => m.local ? l10n.modelLocal : l10n.modelThirdParty,
  };
  if (m.backAt case final at?) return '$who · ${l10n.chatModelAtLimit(modelBackAt(context, at))}';
  if (!m.available) return '$who · ${l10n.modelUnavailable}';
  final use = switch (m.goodFor.firstOrNull) {
    'all_round' => l10n.chatModelUseAllRound,
    'short_questions' => l10n.chatModelUseShortQuestions,
    'quick_writing' => l10n.chatModelUseQuickWriting,
    'careful_writing' => l10n.chatModelUseCarefulWriting,
    'reasoning' => l10n.chatModelUseReasoning,
    'languages' => l10n.chatModelUseLanguages,
    'coding' => l10n.chatModelUseCoding,
    _ => null,
  };
  return [
    who,
    ?use,
    if (m.readsDocuments case final reads?) reads ? l10n.chatModelReadsDocuments : l10n.chatModelNoDocuments,
    if (m.mayTrainOnPrompts) l10n.modelTrainsOnPrompts,
  ].join(' · ');
}

class ModelPreferencesSection extends ConsumerStatefulWidget {
  const ModelPreferencesSection({super.key});

  @override
  ConsumerState<ModelPreferencesSection> createState() => _ModelPreferencesSectionState();
}

class _ModelPreferencesSectionState extends ConsumerState<ModelPreferencesSection> {
  bool _saving = false;

  Future<void> _apply(Future<void> Function() action, String done) async {
    setState(() => _saving = true);
    try {
      await action();
      ref.invalidate(modelSettingsProvider);
      if (mounted) AuraSnackbar.show(context, message: done, kind: AuraSnackbarKind.success);
    } catch (e) {
      if (mounted) {
        AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final view = ref.watch(modelSettingsProvider);
    return view.when(
      loading: () => const AuraCard(child: Center(child: CircularProgressIndicator())),
      error: (e, _) => AuraCard(
        child: AuraFailureView(
          failure: AuraFailure.from(e),
          compact: true,
          onRetry: () => ref.invalidate(modelSettingsProvider),
        ),
      ),
      data: (v) {
        final client = ref.read(accountClientProvider);
        final palette = AuraPalette.of(context);
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            AuraCard(
              key: const Key('model-preferences'),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(l10n.modelPrefsTitle, style: Theme.of(context).textTheme.titleMedium),
                  const SizedBox(height: AuraSpacing.xs),
                  Text(l10n.modelPrefsExplainer, style: Theme.of(context).textTheme.bodySmall),
                  const SizedBox(height: AuraSpacing.md),
                  DropdownButtonFormField<String?>(
                    key: const Key('model-routing-policy'),
                    initialValue: v.settings.routingPolicy,
                    decoration: InputDecoration(labelText: l10n.modelPrefsPolicyLabel),
                    items: [
                      DropdownMenuItem<String?>(
                        value: null,
                        child: Text(l10n.modelPrefsPolicyDefault(
                          routingPolicyLabel(context, v.effective.routingPolicy ?? ''),
                        )),
                      ),
                      for (final p in v.routingPolicies)
                        DropdownMenuItem<String?>(value: p, child: Text(routingPolicyLabel(context, p))),
                    ],
                    onChanged: _saving
                        ? null
                        : (p) => _apply(
                              () => client.saveModelSettings(v.settings.copyWith(routingPolicy: p)),
                              l10n.modelPrefsSaved,
                            ),
                  ),
                  const SizedBox(height: AuraSpacing.sm),
                  // Its own Material: AuraCard paints a DecoratedBox, which would hide the tile's ink.
                  Material(
                    type: MaterialType.transparency,
                    child: SwitchListTile(
                    key: const Key('model-require-local'),
                    contentPadding: EdgeInsets.zero,
                    title: Text(l10n.modelPrefsRequireLocal),
                    subtitle: v.anyLocalModel ? null : Text(l10n.modelPrefsRequireLocalNone),
                    value: v.settings.requireLocal ?? false,
                    onChanged: _saving || (!v.anyLocalModel && v.settings.requireLocal != true)
                        ? null
                        : (on) => _apply(
                              () => client.saveModelSettings(v.settings.copyWith(requireLocal: on ? true : null)),
                              l10n.modelPrefsSaved,
                            ),
                    ),
                  ),
                  if (!v.settings.isEmpty)
                    Align(
                      alignment: AlignmentDirectional.centerStart,
                      child: TextButton(
                        key: const Key('model-reset'),
                        onPressed: _saving ? null : () => _apply(client.resetModelSettings, l10n.modelPrefsSaved),
                        child: Text(l10n.modelPrefsReset),
                      ),
                    ),
                ],
              ),
            ),
            const SizedBox(height: AuraSpacing.lg),
            AuraCard(
              key: const Key('model-catalog'),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(l10n.modelsCatalogTitle, style: Theme.of(context).textTheme.titleMedium),
                  const SizedBox(height: AuraSpacing.sm),
                  if (v.models.isEmpty) Text(l10n.modelsCatalogEmpty, style: Theme.of(context).textTheme.bodySmall),
                  for (final m in v.models)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Icon(
                            m.local ? Icons.dns_outlined : Icons.cloud_outlined,
                            size: 18,
                            color: m.available ? palette.success : palette.warning,
                          ),
                          const SizedBox(width: AuraSpacing.sm),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(m.displayName, style: Theme.of(context).textTheme.bodyMedium),
                                Text(
                                  catalogModelLine(context, m),
                                  style: TextStyle(fontSize: 12, color: palette.textSecondary),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                ],
              ),
            ),
          ],
        );
      },
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Usage

String _tokens(int value) => NumberFormat.decimalPattern().format(value);

/// One window of the plan's allowance (this hour or today): its messages and the person's tokens,
/// each with a bar, and when it refills.
class _UsageWindowBlock extends StatelessWidget {
  const _UsageWindowBlock({required this.window});

  final UsageWindow window;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final style = Theme.of(context).textTheme.bodyMedium;
    final w = window;
    Widget meter(int used, int allowed) => Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.xs),
          child: LinearProgressIndicator(
            value: (used / allowed).clamp(0.0, 1.0),
            color: used >= allowed ? palette.danger : (used * 100 >= allowed * 80 ? palette.warning : null),
          ),
        );
    return Padding(
      key: Key('usage-window-${w.name}'),
      padding: const EdgeInsets.only(top: AuraSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  w.name == 'hour' ? l10n.usageWindowHour : l10n.usageWindowDay,
                  style: Theme.of(context).textTheme.titleSmall,
                ),
              ),
              if (w.resetsAt != null)
                Text(
                  l10n.usageWindowRefills(TimeOfDay.fromDateTime(w.resetsAt!.toLocal()).format(context)),
                  style: TextStyle(fontSize: 12, color: palette.textSecondary),
                ),
            ],
          ),
          if (w.messagesAllowed > 0) ...[
            const SizedBox(height: AuraSpacing.xs),
            Text(l10n.usageMessages(w.messagesUsed, w.messagesAllowed), style: style),
            meter(w.messagesUsed, w.messagesAllowed),
          ],
          if ((w.tokensAllowed ?? 0) > 0 && w.tokensUsed != null) ...[
            const SizedBox(height: AuraSpacing.sm),
            Text(l10n.usagePlanTokens(_tokens(w.tokensUsed!), _tokens(w.tokensAllowed!)), style: style),
            meter(w.tokensUsed!, w.tokensAllowed!),
          ],
        ],
      ),
    );
  }
}

String _bytes(int b) {
  if (b >= 1 << 30) return '${(b / (1 << 30)).toStringAsFixed(1)} GB';
  if (b >= 1 << 20) return '${(b / (1 << 20)).toStringAsFixed(1)} MB';
  if (b >= 1 << 10) return '${(b / (1 << 10)).toStringAsFixed(0)} KB';
  return '$b B';
}

class AccountUsageCard extends ConsumerWidget {
  const AccountUsageCard({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final usage = ref.watch(accountUsageProvider);
    return AuraCard(
      key: const Key('account-usage'),
      child: usage.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => AuraFailureView(
          failure: AuraFailure.from(e),
          compact: true,
          onRetry: () => ref.invalidate(accountUsageProvider),
        ),
        data: (u) {
          final style = Theme.of(context).textTheme.bodyMedium;
          final small = TextStyle(fontSize: 12, color: palette.textSecondary);
          final used = u.messagesUsed;
          final allowed = u.messagesAllowed;
          final hour = u.windows.where((w) => w.name == 'hour').firstOrNull;
          final day = u.windows.where((w) => w.name == 'day').firstOrNull;
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(l10n.usageServerTitle, style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: AuraSpacing.sm),
              if (!u.metered) Text(l10n.usageNotMetered, style: style),
              if (u.metered && u.planId != null) Text(l10n.usagePlan(u.planId!), style: style),
              // 2026-12-20: this hour and today, each with its refill time. The month follows below.
              for (final w in u.windows)
                if (w.name != 'month' && (w.messagesAllowed > 0 || (w.tokensAllowed ?? 0) > 0))
                  _UsageWindowBlock(window: w),
              if ((hour?.messagesAllowed ?? 0) > 0 && (day?.messagesAllowed ?? 0) > 0)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.sm),
                  child: Text(
                    l10n.usageHourShareNote(hour!.messagesAllowed, day!.messagesAllowed),
                    key: const Key('usage-hour-share-note'),
                    style: small,
                  ),
                ),
              if (u.windows.isNotEmpty) ...[
                const SizedBox(height: AuraSpacing.md),
                Text(l10n.usageWindowMonth, style: Theme.of(context).textTheme.titleSmall),
              ],
              if (used != null && allowed != null && allowed > 0) ...[
                const SizedBox(height: AuraSpacing.xs),
                Text(l10n.usageMessages(used, allowed), style: style),
                const SizedBox(height: AuraSpacing.xs),
                LinearProgressIndicator(
                  value: (used / allowed).clamp(0.0, 1.0),
                  color: used >= allowed ? palette.danger : null,
                ),
              ],
              if (u.storageUsedBytes != null && u.storageAllowedBytes != null) ...[
                const SizedBox(height: AuraSpacing.sm),
                Text(l10n.usageStorage(_bytes(u.storageUsedBytes!), _bytes(u.storageAllowedBytes!)), style: style),
              ],
              if ((u.planTokensAllowed ?? 0) > 0 && u.planTokensUsed != null) ...[
                const SizedBox(height: AuraSpacing.sm),
                Text(
                  l10n.usagePlanTokens(_tokens(u.planTokensUsed!), _tokens(u.planTokensAllowed!)),
                  key: const Key('usage-plan-tokens'),
                  style: style,
                ),
                const SizedBox(height: AuraSpacing.xs),
                LinearProgressIndicator(
                  value: (u.planTokensUsed! / u.planTokensAllowed!).clamp(0.0, 1.0),
                  color: u.planTokensUsed! >= u.planTokensAllowed! ? palette.danger : null,
                ),
              ],
              if ((u.codingTokensAllowed ?? 0) > 0 && u.codingTokensUsed != null) ...[
                const SizedBox(height: AuraSpacing.sm),
                Text(
                  l10n.usageCodingTokens(_tokens(u.codingTokensUsed!), _tokens(u.codingTokensAllowed!)),
                  key: const Key('usage-coding-tokens'),
                  style: style,
                ),
                const SizedBox(height: AuraSpacing.xs),
                LinearProgressIndicator(
                  value: (u.codingTokensUsed! / u.codingTokensAllowed!).clamp(0.0, 1.0),
                  color: u.codingTokensUsed! >= u.codingTokensAllowed! ? palette.danger : null,
                ),
              ],
              if (u.tokensAvailable && u.totalTokens != null) ...[
                const SizedBox(height: AuraSpacing.sm),
                Text(l10n.usageTokens(u.totalTokens!, u.turns ?? 0), style: style),
              ],
              if (u.metered && u.resetsAt != null) ...[
                const SizedBox(height: AuraSpacing.xs),
                Text(
                  l10n.usageResets(MaterialLocalizations.of(context).formatMediumDate(u.resetsAt!.toLocal())),
                  style: small,
                ),
              ],
              if (u.history.length > 1) ...[
                const SizedBox(height: AuraSpacing.md),
                Text(l10n.usageHistoryTitle, style: Theme.of(context).textTheme.titleSmall),
                for (final month in u.history)
                  Padding(
                    padding: const EdgeInsets.only(top: AuraSpacing.xs),
                    child: Row(
                      children: [
                        Expanded(child: Text(month.period, style: small)),
                        Text(month.messagesUsed.toString(), style: small),
                      ],
                    ),
                  ),
              ],
            ],
          );
        },
      ),
    );
  }
}
