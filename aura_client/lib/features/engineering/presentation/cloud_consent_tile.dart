import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Whether Settings has a [CloudConsentTile]: only for someone who agreed to the cloud notice. Anyone else
/// has nothing to withdraw, and most people never open a cloud session.
final cloudConsentGivenProvider =
    Provider.autoDispose<bool>((ref) => ref.watch(cloudConsentProvider).value?.accepted ?? false);

/// Settings, Code: agreement to the cloud sessions notice, and the way to withdraw it (the notice
/// promises one). Withdrawing stops cloud sessions until the person agrees again.
class CloudConsentTile extends ConsumerStatefulWidget {
  const CloudConsentTile({super.key});

  @override
  ConsumerState<CloudConsentTile> createState() => _CloudConsentTileState();
}

class _CloudConsentTileState extends ConsumerState<CloudConsentTile> {
  var _withdrawing = false;

  Future<void> _confirmAndWithdraw() async {
    if (_withdrawing) return;
    final l10n = context.l10n;
    final confirmed = await AuraDialog.show<bool>(
      context: context,
      title: l10n.engineerCloudConsentWithdrawTitle,
      confirmLabel: l10n.engineerConsentWithdraw,
      cancelLabel: l10n.cancel,
      confirmDestructive: true,
      // showDialog pushes onto the root navigator; this page sits under a ShellRoute.
      onConfirm: () => Navigator.of(context, rootNavigator: true).pop(true),
      child: Text(l10n.engineerCloudConsentWithdrawBody, style: Theme.of(context).textTheme.bodyMedium),
    );
    if (confirmed != true || !mounted) return;

    // Read before the request: the row is gone once the withdrawal is on record.
    final messenger = ScaffoldMessenger.of(context);
    final palette = AuraPalette.of(context);
    final container = ProviderScope.containerOf(context, listen: false);
    setState(() => _withdrawing = true);
    try {
      await ref.read(cloudConsentClientProvider).withdraw();
      container
        ..invalidate(cloudConsentProvider)
        // What a new session may offer changed with it.
        ..invalidate(agentsProvider);
      AuraSnackbar.showOn(
        messenger,
        palette: palette,
        message: l10n.engineerCloudConsentWithdrawn,
        kind: AuraSnackbarKind.success,
      );
    } catch (error) {
      AuraSnackbar.showOn(
        messenger,
        palette: palette,
        message: l10n.engineerConsentWithdrawFailed(AuraFailure.from(error).message),
        kind: AuraSnackbarKind.error,
      );
    } finally {
      if (mounted) setState(() => _withdrawing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return AuraListTile(
      icon: Icons.cloud_outlined,
      title: l10n.engineerCloudConsentStatusOn,
      subtitle: l10n.engineerCloudConsentStatusOnSubtitle,
      trailing: _withdrawing
          ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
          : AuraButton(
              key: const ValueKey('cloud-consent-withdraw'),
              label: l10n.engineerConsentWithdraw,
              variant: AuraButtonVariant.ghost,
              onPressed: _confirmAndWithdraw,
            ),
    );
  }
}
