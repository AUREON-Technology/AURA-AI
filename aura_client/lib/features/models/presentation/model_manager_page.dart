import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/ai_router/aura_ai_router.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart';

/// Whether AURA can be reached, and which models serve this person.
///
/// The reachability card says only what a check showed: it checks on open, says "checking"
/// while one runs, and never shows AURA as reachable before a check has answered (audit UX-08:
/// it used to show the reachable icon with the router's initial status, before any check).
class ModelManagerPage extends ConsumerStatefulWidget {
  const ModelManagerPage({super.key});

  @override
  ConsumerState<ModelManagerPage> createState() => _ModelManagerPageState();
}

class _ModelManagerPageState extends ConsumerState<ModelManagerPage> {
  bool _checking = false;

  /// Set once a check from this page has answered.
  bool _checked = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _check();
    });
  }

  Future<void> _check() async {
    if (_checking) return;
    setState(() => _checking = true);
    try {
      await ref.read(aiRouter).probeGateway();
    } catch (_) {
      // probeGateway records an unreachable status itself.
    } finally {
      if (mounted) {
        setState(() {
          _checking = false;
          _checked = true;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final status = ref.watch(aiRouterStatusProvider);
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final reachable = !status.isOffline;
    final (IconData icon, Color color, String headline) = _checking || !_checked
        ? (Icons.cloud_sync_outlined, palette.textSecondary, l10n.modelsChecking)
        : reachable
            ? (Icons.cloud_done_outlined, palette.success, l10n.modelsReachable)
            : (Icons.cloud_off_outlined, palette.danger, l10n.modelsUnreachable);

    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        title: Text(l10n.engineStatusTitle, style: Theme.of(context).textTheme.headlineMedium),
      ),
      body: ListView(
        padding: const EdgeInsets.all(AuraSpacing.lg),
        children: [
          AuraCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Icon(icon, color: color),
                    const SizedBox(width: AuraSpacing.md),
                    Expanded(
                      child: Text(headline, key: const Key('models-reachability'), style: Theme.of(context).textTheme.titleSmall),
                    ),
                  ],
                ),
                const SizedBox(height: AuraSpacing.sm),
                if (_checked && !_checking && !reachable)
                  Text(l10n.modelsUnreachableHelp, key: const Key('models-unreachable-help'), style: Theme.of(context).textTheme.bodySmall)
                else
                  Text(
                    _checked && status.latencyMs > 0
                        ? l10n.modelsLastResponse(status.latencyMs.toStringAsFixed(0))
                        : l10n.modelsNoRequestsYet,
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                const SizedBox(height: AuraSpacing.md),
                AuraButton(
                  key: const Key('models-check-again'),
                  label: l10n.modelsCheckAgain,
                  variant: AuraButtonVariant.secondary,
                  loading: _checking,
                  onPressed: _checking ? null : _check,
                ),
              ],
            ),
          ),
          const SizedBox(height: AuraSpacing.lg),
          // Audit C7: which models serve this person, and their standing routing preferences.
          const ModelPreferencesSection(),
          const SizedBox(height: AuraSpacing.lg),
          AuraCard(
            child: Text(
              l10n.modelsServerNote,
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ),
        ],
      ),
    );
  }
}
