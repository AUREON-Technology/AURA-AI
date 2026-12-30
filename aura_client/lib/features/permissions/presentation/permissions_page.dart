// Settings > Permissions (ADR-085; simpler app, step 4): the mode new chats start in, the saved
// rules by what they do with where each applies and removing one (a swipe or the button, both
// confirmed), what was allowed and refused, and the agreements about sharing code. Folded under
// Advanced: adding a rule, the always-asks list (read-only), how much a build asks, and what ran
// because of a rule, the mode or a plan.
//
// Rules and patterns are code-like text (`Command(npm test *)`), shown left to right in an Arabic
// page too.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/features/engineering/presentation/cloud_consent_tile.dart';
import 'package:aura_client/features/engineering/presentation/engineer_consent_tile.dart';
import 'package:aura_client/features/engineering/presentation/engineer_preferences_page.dart' show ReviewProfileCard;
import 'package:aura_client/l10n/l10n.dart';

import '../data/permissions_repository.dart';
import 'permission_labels.dart';

/// The rule kinds the form offers before "Another tool", in this order.
const _formKinds = ['command', 'edit', 'clone', 'push'];

class PermissionsPage extends ConsumerWidget {
  const PermissionsPage({super.key, this.sessionId});

  /// The chat the page was opened from, if any: a "This chat" rule is saved for it.
  final String? sessionId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final info = ref.watch(permissionsInfoProvider);
    return Scaffold(
      appBar: AppBar(title: Text(l10n.permTitle)),
      body: info.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (error, _) => AuraFailureView(
          failure: AuraFailure.from(error),
          onRetry: () => ref.invalidate(permissionsInfoProvider),
        ),
        data: (info) => info.supported
            // The rows look as they do on every other page of Settings; the IDE keeps its own look.
            ? isDesktopIde
                ? _PermissionsBody(info: info, sessionId: sessionId)
                : AuraListTileStyle(child: _PermissionsBody(info: info, sessionId: sessionId))
            : Center(
                child: AuraEmptyState(
                  key: const Key('permissions-unsupported'),
                  icon: Icons.verified_user_outlined,
                  title: l10n.permTitle,
                  message: l10n.permUnsupported,
                ),
              ),
      ),
    );
  }
}

class _PermissionsBody extends ConsumerWidget {
  const _PermissionsBody({required this.info, this.sessionId});

  final PermissionsInfo info;
  final String? sessionId;

  Future<void> _setDefault(BuildContext context, WidgetRef ref, String mode) async {
    final messenger = ScaffoldMessenger.maybeOf(context);
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    try {
      await ref.read(permissionsRepositoryProvider).setDefaultMode(mode);
      ref.invalidate(permissionsInfoProvider);
      if (messenger != null) {
        AuraSnackbar.showOn(messenger, palette: palette, message: l10n.permDefaultModeSaved, kind: AuraSnackbarKind.success);
      }
    } catch (_) {
      if (messenger != null) {
        AuraSnackbar.showOn(messenger, palette: palette, message: l10n.permChangeFailed, kind: AuraSnackbarKind.error);
      }
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final palette = AuraPalette.of(context);
    final limits = info.limits;
    final groups = [
      ('allow', l10n.permAllowHeader),
      ('ask', l10n.permAskHeader),
      ('deny', l10n.permDenyHeader),
    ];
    final canAdd = info.canAlwaysAllow || sessionId != null;
    final muted = theme.textTheme.bodySmall?.copyWith(color: palette.textSecondary);
    // Patterns, limits and the log: for the few who write their own rules. Folded on a phone and on
    // the web, open in the desktop IDE, whose people came for exactly this.
    final advanced = [
      Align(
        alignment: AlignmentDirectional.centerStart,
        child: TextButton.icon(
          key: const Key('permissions-add-rule'),
          onPressed: canAdd ? () => _showAddRule(context, ref, info, sessionId) : null,
          icon: const Icon(Icons.add),
          label: Text(l10n.permAddRule),
        ),
      ),
      if (!canAdd)
        Padding(
          padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
          child: Text(l10n.permAddRuleNeedsChat, style: theme.textTheme.bodySmall),
        ),
      if (limits.chatRuleHours != null && limits.alwaysRuleDays != null)
        Text(l10n.permLimits(limits.chatRuleHours!, limits.alwaysRuleDays!), style: muted),
      if (limits.runActions != null && limits.runMinutes != null)
        Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.xs),
          child: Text(l10n.permRunLimit(limits.runActions!, limits.runMinutes!), style: muted),
        ),
      const SizedBox(height: AuraSpacing.lg),

      // Always asks: read-only.
      AuraSectionLabel(l10n.permAlwaysAsksTitle),
      Padding(
        padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
        child: Text([l10n.permAlwaysAsksIntro, l10n.permLockNote].join(' '), style: theme.textTheme.bodySmall),
      ),
      _ListCard(
        child: Column(
          children: [
            for (final key in info.alwaysAsks)
              ListTile(
                key: Key('permissions-always-$key'),
                leading: Icon(permissionLockIcon(key)),
                title: Text(permissionLockLabel(l10n, key)),
                trailing: Icon(Icons.lock_outline, size: 18, color: palette.textSecondary),
              ),
          ],
        ),
      ),
      const SizedBox(height: AuraSpacing.lg),

      // How much a build asks (audit C7): the desktop IDE has a page of its own for it.
      if (!isDesktopIde) ...[const ReviewProfileCard(), const SizedBox(height: AuraSpacing.lg)],

      // Activity.
      AuraSectionLabel(l10n.permActivityTitle),
      const _ActivityList(),
    ];
    return ListView(
      key: const Key('permissions-list'),
      padding: const EdgeInsets.all(AuraSpacing.lg),
      children: [
        // The mode new chats start in.
        AuraSectionLabel(l10n.permInNewChats),
        _ListCard(
          child: Column(
            children: [
              for (final mode in kPermissionModes)
                ListTile(
                  key: Key('permissions-default-$mode'),
                  enabled: info.modes.contains(mode),
                  selected: info.defaultMode == mode,
                  title: Text(permissionModeLabel(l10n, mode)),
                  subtitle: Text(
                    info.modes.contains(mode)
                        ? permissionModeDescription(l10n, mode)
                        : '${permissionModeDescription(l10n, mode)} · ${l10n.permModeProTeam}',
                  ),
                  trailing: info.defaultMode == mode ? Icon(Icons.check, color: palette.brandOnSurfaceText) : null,
                  onTap: info.modes.contains(mode) && info.defaultMode != mode
                      ? () => _setDefault(context, ref, mode)
                      : null,
                ),
            ],
          ),
        ),
        const SizedBox(height: AuraSpacing.lg),

        // Saved answers: what always runs, what is asked every time, and what never runs.
        for (final (effect, title) in groups)
          if (effect == 'allow' || info.withEffect(effect).isNotEmpty) ...[
            AuraSectionLabel(title, key: Key('permissions-group-$effect')),
            if (info.withEffect(effect).isEmpty)
              Padding(
                padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
                child: Text(l10n.permNoRules, key: const Key('permissions-no-rules'), style: theme.textTheme.bodyMedium),
              )
            else
              _ListCard(
                child: Column(
                  children: [
                    for (final rule in info.withEffect(effect)) _RuleRow(rule: rule),
                  ],
                ),
              ),
            const SizedBox(height: AuraSpacing.lg),
          ],

        // Every call AURA asked about and the answer. The desktop IDE lists it beside this page.
        if (!isDesktopIde) ...[
          _ListCard(
            child: AuraListTile(
              key: const Key('permissions-approval-history'),
              icon: Icons.history,
              title: l10n.permHistory,
              onTap: () => unawaited(context.push('/approvals')),
            ),
          ),
          const SizedBox(height: AuraSpacing.lg),
        ],

        // Whether builds may send code to Anthropic, and the cloud notice, each with its way out.
        AuraSectionLabel(l10n.permSharing),
        _ListCard(
          child: Column(
            children: [
              const EngineerConsentTile(),
              if (ref.watch(cloudConsentGivenProvider)) ...[const Divider(height: 1), const CloudConsentTile()],
            ],
          ),
        ),
        const SizedBox(height: AuraSpacing.lg),

        if (isDesktopIde)
          ...advanced
        else
          _ListCard(
            child: ExpansionTile(
              key: const Key('permissions-advanced'),
              title: Text(l10n.permAdvanced),
              subtitle: Text(l10n.permAdvancedHint),
              shape: const Border(),
              childrenPadding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
              expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
              children: advanced,
            ),
          ),
      ],
    );
  }
}

/// One rule: its label in code type, its scope, and Revoke. A swipe revokes too, after the same
/// confirmation.
class _RuleRow extends ConsumerWidget {
  const _RuleRow({required this.rule});

  final PermissionRule rule;

  Future<bool> _confirmAndRevoke(BuildContext context, WidgetRef ref) async {
    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.maybeOf(context);
    final palette = AuraPalette.of(context);
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text(l10n.permRevokeTitle),
        content: Text(l10n.permRevokeBody('\u2068${rule.label}\u2069')),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: Text(l10n.cancel),
          ),
          TextButton(
            key: const Key('permissions-revoke-confirm'),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: Text(l10n.permRevoke, style: TextStyle(color: palette.danger)),
          ),
        ],
      ),
    );
    if (confirmed != true) return false;
    try {
      await ref.read(permissionsRepositoryProvider).revoke(rule);
      ref.invalidate(permissionsInfoProvider);
      ref.invalidate(permissionActivityProvider);
      if (messenger != null) {
        AuraSnackbar.showOn(messenger, palette: palette, message: l10n.permRevoked, kind: AuraSnackbarKind.success);
      }
      return true;
    } catch (_) {
      if (messenger != null) {
        AuraSnackbar.showOn(messenger, palette: palette, message: l10n.permChangeFailed, kind: AuraSnackbarKind.error);
      }
      return false;
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final ends = rule.expiresAt;
    // Where it applies, and when it ends: an "always" rule says only the day it ends.
    final scope = [
      if (rule.isScheduled)
        l10n.permScopeScheduled
      else if (rule.scope == 'chat')
        l10n.permScopeChat
      else if (ends == null)
        l10n.permScopeAlways,
      if (ends != null && rule.scope != 'chat')
        l10n.permUntil(MaterialLocalizations.of(context).formatShortMonthDay(ends.toLocal())),
    ].join(' · ');
    final row = ListTile(
      key: Key('permissions-rule-${rule.id}'),
      title: LtrContent(
        child: Align(
          alignment: AlignmentDirectional.centerStart,
          child: Text(rule.label, style: AuraTypography.code(palette, fontSize: 14)),
        ),
      ),
      subtitle: Padding(
        padding: const EdgeInsets.only(top: AuraSpacing.xs),
        child: Text(
          scope,
          key: Key('permissions-rule-${rule.id}-scope'),
          style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
        ),
      ),
      trailing: TextButton(
        key: Key('permissions-revoke-${rule.id}'),
        style: TextButton.styleFrom(foregroundColor: palette.danger),
        onPressed: () => _confirmAndRevoke(context, ref),
        child: Text(l10n.permRevoke),
      ),
    );
    return Dismissible(
      key: ValueKey('permissions-dismiss-${rule.id}'),
      direction: DismissDirection.endToStart,
      background: Container(
        color: palette.danger.withValues(alpha: 0.15),
        alignment: AlignmentDirectional.centerEnd,
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg),
        child: Icon(Icons.delete_outline, color: palette.danger),
      ),
      confirmDismiss: (_) => _confirmAndRevoke(context, ref),
      child: row,
    );
  }
}

class _ActivityList extends ConsumerWidget {
  const _ActivityList();

  static String _line(AppLocalizations l10n, PermissionActivity event) {
    if (event.action.endsWith('.permitted')) return l10n.permActivityRan(event.tool ?? event.action);
    return switch (event.action) {
      'permission_rule.add' => l10n.permActivityRuleAdded,
      'permission_rule.revoke' => l10n.permActivityRuleRevoked,
      'permission_mode.default' => l10n.permActivityDefaultMode,
      _ => l10n.permActivityOther,
    };
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final activity = ref.watch(permissionActivityProvider);
    return activity.when(
      loading: () => const Padding(
        padding: EdgeInsets.all(AuraSpacing.lg),
        child: Center(child: CircularProgressIndicator()),
      ),
      error: (error, _) => AuraFailureView(
        failure: AuraFailure.from(error),
        onRetry: () => ref.invalidate(permissionActivityProvider),
      ),
      data: (events) => events.isEmpty
          ? Padding(
              padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
              child: Text(l10n.permActivityEmpty, key: const Key('permissions-activity-empty')),
            )
          : _ListCard(
              child: Column(
                children: [
                  for (final (i, event) in events.indexed)
                    ListTile(
                      key: Key('permissions-activity-$i'),
                      dense: true,
                      leading: Icon(
                        event.action.endsWith('.permitted') ? Icons.play_circle_outline : Icons.tune,
                        size: 20,
                      ),
                      title: Text(_line(l10n, event)),
                      subtitle: Text([
                        if (event.at != null)
                          '${MaterialLocalizations.of(context).formatShortDate(event.at!.toLocal())} '
                              '${MaterialLocalizations.of(context).formatTimeOfDay(TimeOfDay.fromDateTime(event.at!.toLocal()))}',
                        ?event.reason,
                      ].join(' · ')),
                    ),
                ],
              ),
            ),
    );
  }
}

Future<void> _showAddRule(BuildContext context, WidgetRef ref, PermissionsInfo info, String? sessionId) {
  return showDialog<void>(
    context: context,
    builder: (_) => AddPermissionRuleDialog(info: info, sessionId: sessionId),
  );
}

/// The "Add rule" form: what AURA does (allow, ask, deny), the kind of action or a tool, an
/// optional pattern, and where it applies. The server checks the pattern and refuses one too broad.
class AddPermissionRuleDialog extends ConsumerStatefulWidget {
  const AddPermissionRuleDialog({super.key, required this.info, this.sessionId});

  final PermissionsInfo info;
  final String? sessionId;

  @override
  ConsumerState<AddPermissionRuleDialog> createState() => _AddPermissionRuleDialogState();
}

class _AddPermissionRuleDialogState extends ConsumerState<AddPermissionRuleDialog> {
  static const _otherTool = '__tool__';

  final _pattern = TextEditingController();
  final _toolName = TextEditingController();
  String _effect = 'allow';
  String _kind = 'command';
  late String _scope;
  bool _saving = false;
  String? _error;

  List<String> get _kinds {
    final fromServer = widget.info.kinds;
    final ordered = [
      for (final k in _formKinds)
        if (fromServer.isEmpty || fromServer.contains(k)) k,
      for (final k in fromServer)
        if (!_formKinds.contains(k)) k,
    ];
    return [...ordered, _otherTool];
  }

  List<String> get _scopes => [
        if (widget.sessionId != null) 'chat',
        if (widget.info.canAlwaysAllow) 'always',
      ];

  @override
  void initState() {
    super.initState();
    _scope = _scopes.isEmpty ? 'chat' : _scopes.last;
  }

  @override
  void dispose() {
    _pattern.dispose();
    _toolName.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final tool = _kind == _otherTool ? _toolName.text.trim() : _kind;
    if (tool.isEmpty || _saving) return;
    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.maybeOf(context);
    final palette = AuraPalette.of(context);
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await ref.read(permissionsRepositoryProvider).addRule(
            effect: _effect,
            tool: tool,
            pattern: _pattern.text,
            scope: _scope,
            sessionId: _scope == 'chat' ? widget.sessionId : null,
          );
      ref.invalidate(permissionsInfoProvider);
      ref.invalidate(permissionActivityProvider);
      if (!mounted) return;
      Navigator.of(context).pop();
      if (messenger != null) {
        AuraSnackbar.showOn(messenger, palette: palette, message: l10n.permRuleAdded, kind: AuraSnackbarKind.success);
      }
    } on AuraApiError catch (e) {
      // The server's own reason (a pattern too broad, a missing pattern), in its words.
      if (mounted) {
        setState(() {
          _saving = false;
          _error = e.message.isNotEmpty ? e.message : l10n.permChangeFailed;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _saving = false;
          _error = l10n.permChangeFailed;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final theme = Theme.of(context);
    final palette = AuraPalette.of(context);
    final scopes = _scopes;
    return AlertDialog(
      title: Text(l10n.permAddRule),
      content: SizedBox(
        width: 420,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(l10n.permAddRuleEffect, style: theme.textTheme.labelLarge),
              const SizedBox(height: AuraSpacing.xs),
              SegmentedButton<String>(
                key: const Key('permissions-form-effect'),
                segments: [
                  for (final effect in const ['allow', 'ask', 'deny'])
                    ButtonSegment(value: effect, label: Text(permissionEffectLabel(l10n, effect))),
                ],
                selected: {_effect},
                onSelectionChanged: (v) => setState(() => _effect = v.first),
              ),
              const SizedBox(height: AuraSpacing.md),
              DropdownButtonFormField<String>(
                key: const Key('permissions-form-kind'),
                initialValue: _kind,
                decoration: InputDecoration(labelText: l10n.permAddRuleKind),
                items: [
                  for (final kind in _kinds)
                    DropdownMenuItem(
                      value: kind,
                      child: Text(kind == _otherTool ? l10n.permKindOtherTool : permissionKindLabel(l10n, kind)),
                    ),
                ],
                onChanged: (v) => setState(() => _kind = v ?? 'command'),
              ),
              if (_kind == _otherTool) ...[
                const SizedBox(height: AuraSpacing.sm),
                LtrContent(
                  child: TextField(
                    key: const Key('permissions-form-tool'),
                    controller: _toolName,
                    decoration: InputDecoration(labelText: l10n.permToolName),
                    style: AuraTypography.code(palette, fontSize: 14),
                  ),
                ),
              ],
              const SizedBox(height: AuraSpacing.sm),
              // A pattern is a command or a path: typed and shown left to right in either language.
              LtrContent(
                child: TextField(
                  key: const Key('permissions-form-pattern'),
                  controller: _pattern,
                  maxLength: 300,
                  decoration: InputDecoration(
                    labelText: l10n.permAddRulePattern,
                    hintText: l10n.permAddRulePatternHint,
                  ),
                  style: AuraTypography.code(palette, fontSize: 14),
                ),
              ),
              if (scopes.length > 1) ...[
                Text(l10n.permAddRuleScope, style: theme.textTheme.labelLarge),
                const SizedBox(height: AuraSpacing.xs),
                SegmentedButton<String>(
                  key: const Key('permissions-form-scope'),
                  segments: [
                    for (final scope in scopes)
                      ButtonSegment(
                        value: scope,
                        label: Text(scope == 'chat' ? l10n.permScopeChat : l10n.permScopeAlways),
                      ),
                  ],
                  selected: {_scope},
                  onSelectionChanged: (v) => setState(() => _scope = v.first),
                ),
              ],
              if (_error != null) ...[
                const SizedBox(height: AuraSpacing.sm),
                Text(
                  _error!,
                  key: const Key('permissions-form-error'),
                  style: theme.textTheme.bodySmall?.copyWith(color: palette.danger),
                ),
              ],
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: _saving ? null : () => Navigator.of(context).pop(),
          child: Text(l10n.cancel),
        ),
        FilledButton(
          key: const Key('permissions-form-save'),
          onPressed: _saving || scopes.isEmpty ? null : _save,
          child: Text(l10n.permAddRuleSave),
        ),
      ],
    );
  }
}

/// A card of list rows. The rows paint their ink on their own transparent [Material], since the
/// card's background would otherwise hide it.
class _ListCard extends StatelessWidget {
  const _ListCard({required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) => AuraCard(
        padding: EdgeInsets.zero,
        child: Material(type: MaterialType.transparency, child: child),
      );
}
