// Words and icons for the permission modes, rule scopes, kinds and always-asks reasons (ADR-085).
// One place, so the chip, the sheet, the approval card and the Settings page say the same thing.

import 'package:flutter/material.dart';

import 'package:aura_client/l10n/l10n.dart';

String permissionModeLabel(AppLocalizations l10n, String mode) => switch (mode) {
      'plan' => l10n.permModePlan,
      'edits' => l10n.permModeEdits,
      'auto' => l10n.permModeAuto,
      _ => l10n.permModeAsk,
    };

String permissionModeDescription(AppLocalizations l10n, String mode) => switch (mode) {
      'plan' => l10n.permModePlanDesc,
      'edits' => l10n.permModeEditsDesc,
      'auto' => l10n.permModeAutoDesc,
      _ => l10n.permModeAskDesc,
    };

IconData permissionModeIcon(String mode) => switch (mode) {
      'plan' => Icons.checklist_rtl,
      'edits' => Icons.edit_note,
      'auto' => Icons.bolt_outlined,
      _ => Icons.front_hand_outlined,
    };

/// Why a call always asks, from its `permission_lock` key.
String permissionLockLabel(AppLocalizations l10n, String? key) => switch (key) {
      'private_content' => l10n.permLockPrivateContent,
      'money' => l10n.permLockMoney,
      'delete' => l10n.permLockDelete,
      'outside' => l10n.permLockOutside,
      'deploy' => l10n.permLockDeploy,
      'remote_device' => l10n.permLockRemoteDevice,
      'secret' => l10n.permLockSecret,
      'operator_rule' => l10n.permLockOperatorRule,
      _ => l10n.permLockOther,
    };

IconData permissionLockIcon(String? key) => switch (key) {
      'private_content' => Icons.shield_outlined,
      'money' => Icons.payments_outlined,
      'delete' => Icons.delete_outline,
      'outside' => Icons.send_outlined,
      'deploy' => Icons.rocket_launch_outlined,
      'remote_device' => Icons.phonelink_lock_outlined,
      'secret' => Icons.key_outlined,
      'operator_rule' => Icons.admin_panel_settings_outlined,
      _ => Icons.lock_outline,
    };

/// A rule kind (`command`, `edit`, `clone`, `push`); a tool name is shown as it is.
String permissionKindLabel(AppLocalizations l10n, String kind) => switch (kind) {
      'command' => l10n.permKindCommand,
      'edit' => l10n.permKindEdit,
      'clone' => l10n.permKindClone,
      'push' => l10n.permKindPush,
      _ => kind,
    };

String permissionEffectLabel(AppLocalizations l10n, String effect) => switch (effect) {
      'ask' => l10n.permAskHeader,
      'deny' => l10n.permDenyHeader,
      _ => l10n.permAllowHeader,
    };
