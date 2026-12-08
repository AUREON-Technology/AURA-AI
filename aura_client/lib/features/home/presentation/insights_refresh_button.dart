// The Today screen's manual "analyse again" action for Insights.
//
// `POST /api/v3/insights/generate` used to be only the first-load fallback inside
// `insightsProvider` (it ran when the stored list was empty). This button lets a person ask for it
// on demand: the server re-runs its rule-based analysis of today's data, then the list is read
// again. [InsightsClient.generate] already treats a failure as "nothing new", so a refresh that
// could not reach the server simply leaves the list as it was.

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/insights/insights_client.dart';
import 'package:aura_client/l10n/l10n.dart';

class InsightsRefreshButton extends ConsumerStatefulWidget {
  const InsightsRefreshButton({super.key});

  @override
  ConsumerState<InsightsRefreshButton> createState() => _InsightsRefreshButtonState();
}

class _InsightsRefreshButtonState extends ConsumerState<InsightsRefreshButton> {
  bool _busy = false;

  Future<void> _refresh() async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      await ref.read(insightsClientProvider).generate();
      ref.invalidate(insightsProvider);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final label = context.l10n.homeRefreshInsights;
    return Align(
      alignment: AlignmentDirectional.centerEnd,
      child: _busy
          ? const Padding(
              padding: EdgeInsets.all(AuraSpacing.sm),
              child: SizedBox(
                key: Key('insights-refresh-busy'),
                width: 16,
                height: 16,
                child: CircularProgressIndicator(strokeWidth: 2),
              ),
            )
          : IconButton(
              key: const Key('insights-refresh'),
              tooltip: label,
              icon: Icon(Icons.refresh, size: 18, color: palette.textSecondary),
              onPressed: _refresh,
            ),
    );
  }
}
