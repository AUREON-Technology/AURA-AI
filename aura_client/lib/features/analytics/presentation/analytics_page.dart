// "Usage on this device" (MOB-7): the server's own count, then what this device logged. Colours
// come from the theme's palette, so the page reads in light and dark; each chart takes its height
// from the width its card has rather than from a fixed grid aspect ratio; a failed read offers
// Retry.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:fl_chart/fl_chart.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart';

final telemetryLogsFutureProvider = FutureProvider.autoDispose<List<TelemetryLog>>((ref) async {
  final db = ref.watch(databaseProvider);
  return db.getTelemetry();
});

/// Two columns of cards from this width up; one below it.
const double _twoColumnWidth = 768;

/// A chart's height for the width its card has: about half of it, within readable limits.
double analyticsChartHeight(double width) => (width * 0.5).clamp(140.0, 260.0);

class AnalyticsPage extends ConsumerWidget {
  const AnalyticsPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final logsAsync = ref.watch(telemetryLogsFutureProvider);
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);

    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: palette.background,
        title: Text(l10n.analyticsTitle),
        actions: [
          IconButton(
            tooltip: l10n.refresh,
            icon: const Icon(Icons.refresh),
            onPressed: () => ref.invalidate(telemetryLogsFutureProvider),
          ),
        ],
      ),
      body: logsAsync.when(
        data: (logs) {
          if (logs.isEmpty) {
            // Audit C7: the server's own count (plan, messages, tokens) shows even before this
            // device has logged anything.
            return ListView(
              padding: const EdgeInsets.all(AuraSpacing.lg),
              children: [
                const AccountUsageCard(),
                const SizedBox(height: AuraSpacing.lg),
                AuraEmptyState(
                  key: const Key('analytics-empty'),
                  icon: Icons.bar_chart,
                  title: l10n.analyticsEmptyTitle,
                  message: l10n.analyticsEmptyMessage,
                ),
              ],
            );
          }

          final requests = logs.where((l) => l.eventType == 'request').toList();
          final totalRequests = requests.length;
          final failovers = logs.where((l) => l.eventType == 'failover').length;
          final errors = logs.where((l) => l.eventType == 'error').length;
          final averageLatency =
              totalRequests > 0 ? requests.map((l) => l.latencyMs).reduce((a, b) => a + b) / totalRequests : 0.0;

          // Inference path distribution (server-sse vs failover), not Gemini/offline models.
          final serverSseCount = requests
              .where((l) => (l.modelUsed.contains('server-sse') || l.modelUsed == 'server') && !l.isOffline)
              .length;
          final failoverCount = logs.where((l) => l.eventType == 'failover' || l.isOffline).length;

          final charts = <Widget>[
            _LatencyChartCard(requests: requests),
            _InferencePathsCard(serverSse: serverSseCount, failover: failoverCount),
            _FailoverCard(total: totalRequests, failovers: failovers),
            _LatestLogsCard(logs: logs),
          ];

          return LayoutBuilder(
            builder: (context, constraints) {
              final wide = constraints.maxWidth >= _twoColumnWidth;
              return ListView(
                key: const Key('analytics-list'),
                padding: const EdgeInsets.all(AuraSpacing.lg),
                children: [
                  const AccountUsageCard(),
                  const SizedBox(height: AuraSpacing.lg),
                  _KpiGrid(
                    perRow: wide ? 4 : 2,
                    cards: [
                      _KpiCard(l10n.analyticsTotalRequests, totalRequests.toString(), Icons.forum, palette.brand),
                      _KpiCard(l10n.analyticsAvgLatency, '${averageLatency.toStringAsFixed(0)} ms', Icons.speed,
                          palette.warning),
                      _KpiCard(l10n.analyticsFailovers, failovers.toString(), Icons.loop, palette.info),
                      _KpiCard(l10n.analyticsErrorsLogged, errors.toString(), Icons.error_outline, palette.danger),
                    ],
                  ),
                  const SizedBox(height: AuraSpacing.lg),
                  if (wide)
                    for (var i = 0; i < charts.length; i += 2) ...[
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Expanded(child: charts[i]),
                          const SizedBox(width: AuraSpacing.lg),
                          Expanded(child: i + 1 < charts.length ? charts[i + 1] : const SizedBox.shrink()),
                        ],
                      ),
                      const SizedBox(height: AuraSpacing.lg),
                    ]
                  else
                    for (final chart in charts) ...[chart, const SizedBox(height: AuraSpacing.lg)],
                ],
              );
            },
          );
        },
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (err, _) => Center(
          child: SingleChildScrollView(
            child: AuraFailureView(
              failure: AuraFailure.from(err),
              // A local database error's own text means nothing to the reader.
              showDetail: false,
              onRetry: () => ref.invalidate(telemetryLogsFutureProvider),
            ),
          ),
        ),
      ),
    );
  }
}

/// The four counts, [perRow] to a row, each row as tall as its tallest card.
class _KpiGrid extends StatelessWidget {
  const _KpiGrid({required this.perRow, required this.cards});

  final int perRow;
  final List<Widget> cards;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        for (var i = 0; i < cards.length; i += perRow) ...[
          if (i > 0) const SizedBox(height: AuraSpacing.md),
          IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (var j = i; j < i + perRow; j++) ...[
                  if (j > i) const SizedBox(width: AuraSpacing.md),
                  Expanded(child: j < cards.length ? cards[j] : const SizedBox.shrink()),
                ],
              ],
            ),
          ),
        ],
      ],
    );
  }
}

class _KpiCard extends StatelessWidget {
  const _KpiCard(this.title, this.value, this.icon, this.color);

  final String title;
  final String value;
  final IconData icon;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    return AuraCard(
      padding: const EdgeInsets.all(AuraSpacing.md),
      child: Row(
        children: [
          CircleAvatar(
            backgroundColor: color.withValues(alpha: 0.14),
            radius: 18,
            child: Icon(icon, color: color, size: 20),
          ),
          const SizedBox(width: AuraSpacing.sm),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Text(title, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
                const SizedBox(height: AuraSpacing.xs),
                Text(
                  value,
                  style: text.titleMedium?.copyWith(fontWeight: FontWeight.bold, color: palette.textPrimary),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// A titled card. With [chartHeight] its child is as tall as [analyticsChartHeight] says for the
/// card's width; without, the child takes its own height (a list of rows rather than a chart).
class _ChartCard extends StatelessWidget {
  const _ChartCard({required this.title, required this.child, this.chartHeight = true});

  final String title;
  final Widget child;
  final bool chartHeight;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final heading = Text(
      title,
      style: Theme.of(context).textTheme.titleSmall?.copyWith(fontWeight: FontWeight.bold, color: palette.textPrimary),
    );
    return AuraCard(
      child: LayoutBuilder(
        builder: (context, constraints) => Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            heading,
            const SizedBox(height: AuraSpacing.md),
            if (chartHeight)
              SizedBox(width: double.infinity, height: analyticsChartHeight(constraints.maxWidth), child: child)
            else
              child,
          ],
        ),
      ),
    );
  }
}

/// What a chart says when it has nothing to draw, in the secondary text colour.
class _NoData extends StatelessWidget {
  const _NoData(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Center(
        child: Text(
          text,
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.bodySmall?.copyWith(color: AuraPalette.of(context).textSecondary),
        ),
      );
}

class _LatencyChartCard extends StatelessWidget {
  const _LatencyChartCard({required this.requests});

  /// The request events, oldest first; the last ten are drawn.
  final List<TelemetryLog> requests;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final recent = requests.length > 10 ? requests.sublist(requests.length - 10) : requests;
    final spots = [for (var i = 0; i < recent.length; i++) FlSpot(i.toDouble(), recent[i].latencyMs)];
    return _ChartCard(
      title: l10n.analyticsLatencyHistory,
      child: spots.isEmpty
          ? _NoData(l10n.analyticsInsufficientData)
          : LineChart(
              key: const Key('analytics-latency-chart'),
              LineChartData(
                gridData: const FlGridData(show: false),
                titlesData: const FlTitlesData(show: false),
                borderData: FlBorderData(show: false),
                lineBarsData: [
                  LineChartBarData(
                    spots: spots,
                    isCurved: true,
                    color: palette.brand,
                    barWidth: 3,
                    dotData: const FlDotData(show: true),
                    belowBarData: BarAreaData(show: true, color: palette.brand.withValues(alpha: 0.12)),
                  ),
                ],
              ),
            ),
    );
  }
}

/// A pie slice whose label is drawn in the colour made to sit on [color].
PieChartSectionData _slice(BuildContext context, Color color, Color onColor, int value, String title) =>
    PieChartSectionData(
      color: color,
      value: value.toDouble(),
      title: title,
      radius: 50,
      titleStyle: Theme.of(context).textTheme.labelSmall?.copyWith(fontWeight: FontWeight.bold, color: onColor),
    );

class _InferencePathsCard extends StatelessWidget {
  const _InferencePathsCard({required this.serverSse, required this.failover});

  final int serverSse;
  final int failover;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final sections = [
      if (serverSse > 0) _slice(context, palette.brandFill, palette.onBrand, serverSse, 'server-sse ($serverSse)'),
      if (failover > 0) _slice(context, palette.danger, palette.onDanger, failover, 'failover ($failover)'),
    ];
    return _ChartCard(
      title: l10n.analyticsInferencePaths,
      child: sections.isEmpty ? _NoData(l10n.analyticsNoInferenceData) : PieChart(PieChartData(sections: sections)),
    );
  }
}

class _FailoverCard extends StatelessWidget {
  const _FailoverCard({required this.total, required this.failovers});

  final int total;
  final int failovers;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final success = total - failovers;
    return _ChartCard(
      title: l10n.analyticsFailoverStats,
      child: total == 0
          ? _NoData(l10n.analyticsNoFailoverEvents)
          : PieChart(
              PieChartData(
                sections: [
                  _slice(context, palette.success, palette.onSuccess, success, l10n.analyticsSuccessCount(success)),
                  _slice(context, palette.danger, palette.onDanger, failovers, l10n.analyticsFailoversCount(failovers)),
                ],
              ),
            ),
    );
  }
}

class _LatestLogsCard extends StatelessWidget {
  const _LatestLogsCard({required this.logs});

  final List<TelemetryLog> logs;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final small = Theme.of(context).textTheme.bodySmall;
    // Latest first.
    final latest = logs.reversed.take(5).toList();
    return _ChartCard(
      title: context.l10n.analyticsLatestLogs,
      chartHeight: false,
      child: Column(
        children: [
          for (final log in latest)
            Padding(
              padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      "${log.eventType.toUpperCase()} (${log.modelUsed})",
                      overflow: TextOverflow.ellipsis,
                      style: small?.copyWith(
                        fontWeight: FontWeight.bold,
                        color: log.eventType == 'error' ? palette.danger : palette.textSecondary,
                      ),
                    ),
                  ),
                  const SizedBox(width: AuraSpacing.sm),
                  Text("${log.latencyMs.toStringAsFixed(0)}ms", style: small?.copyWith(color: palette.textSecondary)),
                ],
              ),
            ),
        ],
      ),
    );
  }
}
