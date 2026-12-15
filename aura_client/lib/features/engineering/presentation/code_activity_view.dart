import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'agent_activity_center_page.dart';
import 'engineer_activity_page.dart' show EngineerRunsView;

/// What Code's Activity tab can narrow to.
enum CodeActivityFilter { all, running, builds, changes, background }

/// Code's Activity tab: what the agents did and are doing, in one place. It joins what were five
/// pages of the old Code menu: builds, agent activity and run history ([AgentActivityBody]), the
/// Engineer's pull requests, branches and commands ([EngineerRunsView], "Changes") and background
/// tasks. Each of those pages still opens by its own address.
class CodeActivityView extends StatefulWidget {
  const CodeActivityView({super.key, required this.isWeb, this.header});

  /// Whether to lay out as the web build does on a wide window (the Changes list beside its run).
  final bool isWeb;

  /// Shown above the filter: Code's computer line and tabs.
  final Widget? header;

  @override
  State<CodeActivityView> createState() => _CodeActivityViewState();
}

class _CodeActivityViewState extends State<CodeActivityView> {
  CodeActivityFilter _filter = CodeActivityFilter.all;

  String _label(AppLocalizations l10n, CodeActivityFilter filter) => switch (filter) {
        CodeActivityFilter.all => l10n.agentActivityAll,
        CodeActivityFilter.running => l10n.codeActivityRunning,
        CodeActivityFilter.builds => l10n.codeActivityBuilds,
        CodeActivityFilter.changes => l10n.codeActivityChanges,
        CodeActivityFilter.background => l10n.codeActivityBackground,
      };

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final header = widget.header;
    final body = switch (_filter) {
      CodeActivityFilter.changes => EngineerRunsView(isWeb: widget.isWeb),
      CodeActivityFilter.all => const AgentActivityBody(showFilter: false),
      CodeActivityFilter.running => const AgentActivityBody(showFilter: false, runningOnly: true),
      CodeActivityFilter.builds => const AgentActivityBody(showFilter: false, kinds: {ActivityKind.task}),
      CodeActivityFilter.background => const AgentActivityBody(showFilter: false, kinds: {ActivityKind.subtask}),
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.md, AuraSpacing.md, AuraSpacing.md, 0),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              ?header,
              SingleChildScrollView(
                key: const ValueKey('code-activity-filters'),
                scrollDirection: Axis.horizontal,
                child: Row(
                  children: [
                    for (final filter in CodeActivityFilter.values)
                      Padding(
                        padding: const EdgeInsetsDirectional.only(end: AuraSpacing.xs),
                        child: ChoiceChip(
                          key: ValueKey('code-activity-${filter.name}'),
                          label: Text(_label(l10n, filter)),
                          selected: _filter == filter,
                          onSelected: (_) => setState(() => _filter = filter),
                        ),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
        // Keyed by the filter, so each list keeps its own scroll and polling.
        Expanded(child: KeyedSubtree(key: ValueKey('code-activity-body-${_filter.name}'), child: body)),
      ],
    );
  }
}
