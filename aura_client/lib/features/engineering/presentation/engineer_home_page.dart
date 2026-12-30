import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart' show DateFormat;

import 'package:aura_client/core/ai/chat_repo_choice.dart' show chatRepoChoiceProvider, repoShortName;
import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/design_system/components/aura_refresh_action.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart' show AgentInfo, agentsProvider;
import 'package:aura_client/l10n/l10n.dart';

import '../data/agent_task_repository.dart';
import '../data/cloud_sessions_repository.dart';
import '../data/code_start.dart';
import '../data/engineer_sessions.dart';
import '../data/remote_sessions_repository.dart' show remoteProjectsProvider;
import 'agent_tasks_page.dart' show agentTaskStatusLabel;
import 'code_box.dart';
import 'code_place_sheet.dart' show folderName;
import 'engineer_session_page.dart';
import 'engineer_session_status.dart';
import 'stop_everything.dart';

/// Which part of the list shows.
enum CodeFilter { all, needsYou, running, done }

/// Code: one list of everything AURA works on -- sessions here, on the person's computers and in the
/// cloud, and work that began with a plan -- filtered by how it stands, over one box that starts
/// anything new. Computers, GitHub and "Stop everything" are in the ⋮ menu.
class EngineerHomePage extends ConsumerStatefulWidget {
  const EngineerHomePage({super.key, @visibleForTesting this.isWeb = kIsWeb, this.planFirst = false});

  /// Whether to lay out as the web build does on a wide window: the list beside the open
  /// session. A parameter only so a test can ask the web's answer on the test host.
  final bool isWeb;

  /// Opens with "Show me the plan first" on: the old New build address.
  final bool planFirst;

  @override
  ConsumerState<EngineerHomePage> createState() => _EngineerHomePageState();
}

class _EngineerHomePageState extends ConsumerState<EngineerHomePage> {
  final _search = TextEditingController();
  CodeFilter _filter = CodeFilter.all;
  bool _searching = false;
  bool _showArchived = false;

  /// The session in the pane beside the list (wide web only).
  String? _selected;
  NewSessionRequest? _selectedStart;
  bool _split = false;

  @override
  void initState() {
    super.initState();
    if (widget.planFirst) _planFirst();
  }

  @override
  void didUpdateWidget(EngineerHomePage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.planFirst && !oldWidget.planFirst) _planFirst();
  }

  /// After the frame: a provider must not change while the page builds.
  void _planFirst() => Future.microtask(() {
        if (mounted) ref.read(codeStartProvider.notifier).setPlanFirst(true);
      });

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  /// A session of any kind. Only a chat this device holds opens beside the list on a wide window;
  /// a cloud or IDE session has its own page.
  void _openSession(EngineerSession session) {
    if (session.origin == EngineerSessionOrigin.local) {
      _open(session.id);
    } else {
      unawaited(context.push(session.path));
    }
  }

  void _open(String id, {NewSessionRequest? start}) {
    if (_split) {
      setState(() {
        _selected = id;
        _selectedStart = start;
      });
    } else {
      unawaited(context.push('/engineer-session/$id', extra: start));
    }
  }

  Future<void> _menu(String choice) async {
    switch (choice) {
      case 'computers':
        unawaited(context.push('/engineer-remote-control'));
      case 'github':
        unawaited(context.push('/github-connect'));
      case 'projects':
        unawaited(context.push('/engineer-projects'));
      case 'workspaces':
        unawaited(context.push('/engineer-workspaces'));
      case 'search':
        setState(() => _searching = true);
      case 'archived':
        setState(() => _showArchived = !_showArchived);
      case 'stop':
        if (await stopEverything(context, ref) && mounted) await _refresh();
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    // Audit E5 (2026-11-30): the server's own verdict (`/agents`, `usable`) decides whether this
    // account gets the Engineer at all; while it loads, or on an older server, nothing hides.
    final agents = ref.watch(agentsProvider).value ?? const <AgentInfo>[];
    final locked = agents.any((a) => a.id == 'engineer' && !a.usable);
    // Audit E1: usable by this account, but this server has no model allowed to run it.
    final unservable = !locked && agents.any((a) => a.id == 'engineer' && !a.servable);

    if (locked || unservable) {
      return Scaffold(
        backgroundColor: palette.background,
        appBar: AppBar(
          backgroundColor: palette.background,
          leading: sideMenuLeading(context),
          title: Text(l10n.sideMenuCode),
        ),
        body: Center(
          key: const ValueKey('engineer-unavailable'),
          child: Padding(
            padding: const EdgeInsets.all(AuraSpacing.xl),
            child: locked
                ? AuraEmptyState(
                    icon: Icons.lock_outline,
                    title: l10n.engineerUnavailableTitle,
                    message: l10n.engineerUnavailableMessage,
                  )
                : AuraEmptyState(
                    key: const ValueKey('engineer-unservable'),
                    icon: Icons.cloud_off_outlined,
                    title: l10n.engineerUnservableTitle,
                    message: l10n.engineerUnavailableNotice,
                  ),
          ),
        ),
      );
    }

    // What only some people have is in the menu only for them.
    final hasProjects = ref.watch(remoteProjectsProvider).value?.isNotEmpty ?? false;
    final hasCloud = ref.watch(cloudExecutionProvider).cloudAvailable;
    final hasArchived = ref.watch(engineerHomeSessionsProvider).value?.any((s) => s.archived) ?? false;
    PopupMenuItem<String> item(String value, String label, {Color? color}) => PopupMenuItem(
          key: ValueKey('code-menu-$value'),
          value: value,
          child: Text(label, style: color == null ? null : TextStyle(color: color)),
        );

    // Beside the open session the list owns the bar (over its own column), so the session's bar sits
    // level with it instead of a second one stacking under a full-width one.
    PreferredSizeWidget bar() => AppBar(
          backgroundColor: palette.background,
          leading: sideMenuLeading(context),
          title: Text(l10n.sideMenuCode),
          actions: [
            AuraRefreshAction(isWeb: widget.isWeb, onRefresh: _refresh),
            PopupMenuButton<String>(
              key: const ValueKey('code-menu'),
              tooltip: l10n.engineerMore,
              onSelected: (choice) => unawaited(_menu(choice)),
              itemBuilder: (_) => [
                item('computers', l10n.computersTitle),
                item('github', l10n.engineerMenuGithub),
                if (hasProjects) item('projects', l10n.engineerTabProjects),
                if (hasCloud) item('workspaces', l10n.engineerCloudWorkspacesTitle),
                item('search', l10n.engineerSearchSessions),
                if (hasArchived) item('archived', _showArchived ? l10n.engineerHideArchived : l10n.engineerShowArchived),
                const PopupMenuDivider(),
                item('stop', l10n.codeStopEverything, color: palette.danger),
              ],
            ),
          ],
        );

    return LayoutBuilder(
      builder: (context, box) {
        _split = masterDetailSplits(box.maxWidth, isWeb: widget.isWeb);
        final list = Column(
          children: [
            Expanded(child: _list()),
            AuraReadableWidth(child: CodeBox(onOpen: (id, start) => _open(id, start: start))),
          ],
        );
        if (!_split) {
          return Scaffold(backgroundColor: palette.background, appBar: bar(), body: list);
        }
        final selected = _selected;
        return Scaffold(
          backgroundColor: palette.background,
          body: AuraMasterDetail(
            masterWidth: 400,
            master: Scaffold(backgroundColor: palette.background, appBar: bar(), body: list),
            detail: selected == null
                ? AuraDetailPlaceholder(
                    icon: Icons.code_outlined,
                    title: l10n.engineerPaneTitle,
                    message: l10n.engineerPaneMessage,
                  )
                : EngineerSessionPage(
                    key: ValueKey(selected),
                    sessionId: selected,
                    initialMessage: _selectedStart?.message,
                    initialWorkspaceRoot: _selectedStart?.workspaceRoot,
                    onClosed: () => setState(() {
                      _selected = null;
                      _selectedStart = null;
                    }),
                  ),
          ),
        );
      },
    );
  }

  Future<void> _refresh() async {
    ref.invalidate(agentTasksProvider);
    ref.invalidate(hostFoldersProvider);
    ref.invalidate(agentsProvider);
    refreshEngineerSessions(ref);
  }

  Widget _list() {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final sessionsAsync = ref.watch(engineerHomeSessionsProvider);
    final builds = groupProjects(ref.watch(agentTasksProvider).asData?.value ?? const <AgentTask>[]);
    final query = _search.text.trim().toLowerCase();
    bool matches(String text) => query.isEmpty || text.toLowerCase().contains(query);

    final all = sessionsAsync.value ?? const <EngineerSession>[];
    final found = [for (final s in all) if (matches(s.title ?? l10n.engineerUntitledSession)) s];
    final work = <({CodeFilter group, DateTime at, Widget card})>[
      for (final s in found)
        if (!s.archived) (group: _groupOf(s.status), at: s.updatedAt, card: _sessionCard(s)),
      for (final b in builds)
        if (matches(b.goal)) (group: _buildGroup(b), at: b.latest.createdAt, card: _buildCard(b)),
    ]..sort((a, b) {
        // What needs the person first, then what is running, then the rest; newest first in each.
        final byGroup = a.group.index.compareTo(b.group.index);
        return byGroup != 0 ? byGroup : b.at.compareTo(a.at);
      });
    final waiting = work.where((w) => w.group == CodeFilter.needsYou).length;
    final shown = _filter == CodeFilter.all ? work : [for (final w in work) if (w.group == _filter) w];
    final archived = [for (final s in found) if (s.archived) s];
    final failed = sessionsAsync.hasError;
    final loading = sessionsAsync.isLoading && !sessionsAsync.hasValue;

    return RefreshIndicator(
      onRefresh: _refresh,
      child: ListView(
        key: const ValueKey('code-list'),
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(AuraSpacing.md),
        children: [
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                for (final (filter, label) in [
                  (CodeFilter.all, l10n.codeFilterAll),
                  (CodeFilter.needsYou, l10n.codeFilterNeedsYou(waiting)),
                  (CodeFilter.running, l10n.codeFilterRunning),
                  (CodeFilter.done, l10n.codeFilterDone),
                ])
                  Padding(
                    padding: const EdgeInsetsDirectional.only(end: AuraSpacing.sm),
                    child: ChoiceChip(
                      key: ValueKey('code-filter-${filter.name}'),
                      label: Text(label),
                      showCheckmark: false,
                      selected: _filter == filter,
                      onSelected: (_) => setState(() => _filter = filter),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(height: AuraSpacing.sm),
          if (_searching) ...[
            TextField(
              key: const ValueKey('engineer-search'),
              controller: _search,
              autofocus: true,
              onChanged: (_) => setState(() {}),
              decoration: InputDecoration(
                prefixIcon: const Icon(Icons.search),
                suffixIcon: IconButton(
                  tooltip: l10n.close,
                  icon: const Icon(Icons.close),
                  onPressed: () => setState(() {
                    _search.clear();
                    _searching = false;
                  }),
                ),
                hintText: l10n.engineerSearchSessions,
                isDense: true,
              ),
            ),
            const SizedBox(height: AuraSpacing.sm),
          ],
          // A list that failed is said above whatever the other list holds.
          if (failed)
            AuraFailureView(failure: AuraFailure.from(sessionsAsync.error!), onRetry: () => unawaited(_refresh()))
          else if (loading)
            Padding(
              padding: const EdgeInsets.all(AuraSpacing.xl),
              child: Center(child: CircularProgressIndicator(color: palette.brand)),
            )
          else if (work.isEmpty && query.isEmpty && _filter == CodeFilter.all)
            AuraEmptyState(
              key: const ValueKey('code-empty'),
              icon: Icons.code_outlined,
              title: l10n.codeEmptyTitle,
              message: l10n.codeEmptyMessage,
            )
          else if (shown.isEmpty)
            Padding(
              key: const ValueKey('code-none'),
              padding: const EdgeInsets.all(AuraSpacing.xl),
              child: Text(
                query.isNotEmpty
                    ? l10n.engineerNoSessionsMatch
                    : switch (_filter) {
                        CodeFilter.needsYou => l10n.codeNoneNeedsYou,
                        CodeFilter.running => l10n.codeNoneRunning,
                        _ => l10n.codeNoneDone,
                      },
                textAlign: TextAlign.center,
                style: TextStyle(color: palette.textSecondary),
              ),
            ),
          for (final w in shown) w.card,
          if (_showArchived && archived.isNotEmpty) ...[
            AuraSectionLabel(l10n.codeArchivedHeading),
            for (final s in archived) _sessionCard(s),
          ],
        ],
      ),
    );
  }

  static CodeFilter _groupOf(EngineerSessionStatus status) => switch (status) {
        EngineerSessionStatus.needsApproval || EngineerSessionStatus.needsAnswer => CodeFilter.needsYou,
        EngineerSessionStatus.running => CodeFilter.running,
        _ => CodeFilter.done,
      };

  static CodeFilter _buildGroup(AgentProject build) => switch (build.latest.status) {
        'awaiting_approval' || 'plan_ready' => CodeFilter.needsYou,
        'queued' || 'running' => CodeFilter.running,
        _ => CodeFilter.done,
      };

  Widget _sessionCard(EngineerSession session) => _WorkCard(
        key: ValueKey('engineer-session-card-${session.id}'),
        title: session.title ?? context.l10n.engineerUntitledSession,
        status: EngineerStatusLabel(session.status),
        when: _when(session.updatedAt),
        where: _SessionPlace(session),
        selected: _split && _selected == session.id,
        onTap: () => _openSession(session),
      );

  Widget _buildCard(AgentProject build) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final latest = build.latest;
    final repo = latest.delivery?['repo']?.toString();
    final place = switch (latest.delivery?['target']) {
      'github' => l10n.codePlaceGithub,
      'desktop' => l10n.engineerComputerUnnamed,
      'cloud' => l10n.codePlaceCloud,
      _ => null,
    };
    final pullRequest = latest.status == 'succeeded' && latest.prUrl != null;
    return _WorkCard(
      key: ValueKey('engineer-build-card-${latest.id}'),
      title: build.goal,
      status: Text(
        pullRequest ? l10n.codePullRequestReady : agentTaskStatusLabel(l10n, latest.status),
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: Theme.of(context).textTheme.labelMedium?.copyWith(
              fontWeight: FontWeight.w600,
              color: switch (latest.status) {
                'awaiting_approval' || 'plan_ready' => palette.warning,
                'queued' || 'running' => palette.brandOnSurfaceText,
                'succeeded' => palette.success,
                'failed' => palette.danger,
                _ => palette.textSecondary,
              },
            ),
      ),
      when: _when(latest.createdAt),
      where: _PlaceLine([if (repo != null) repoShortName(repo), ?place]),
      onTap: () => unawaited(context.push('/engineer-tasks/${latest.id}')),
    );
  }

  /// "Just now", "4 min ago", a time today, "Yesterday", or the date.
  String _when(DateTime at) {
    final l10n = context.l10n;
    final locale = Localizations.localeOf(context).toString();
    final now = DateTime.now();
    final local = at.toLocal();
    final ago = now.difference(local);
    if (ago.inMinutes < 1) return l10n.engineerJustNow;
    if (ago.inMinutes < 60) return l10n.engineerMinutesAgo(ago.inMinutes);
    final days = DateTime(now.year, now.month, now.day).difference(DateTime(local.year, local.month, local.day)).inDays;
    if (days == 0) return DateFormat.jm(locale).format(local);
    if (days == 1) return l10n.engineerYesterday;
    return DateFormat.MMMd(locale).format(local);
  }
}

/// One piece of work: its name, how it stands in words, when it last moved, and where it works.
class _WorkCard extends StatelessWidget {
  const _WorkCard({
    super.key,
    required this.title,
    required this.status,
    required this.when,
    required this.where,
    required this.onTap,
    this.selected = false,
  });

  final String title;
  final Widget status;
  final String when;
  final Widget where;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    return Padding(
      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
      child: Semantics(
        selected: selected,
        child: AuraCard(
          onTap: onTap,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: Text(title, maxLines: 2, overflow: TextOverflow.ellipsis, style: text.titleSmall),
                  ),
                  const SizedBox(width: AuraSpacing.sm),
                  Text(when, style: text.labelSmall?.copyWith(color: palette.textSecondary)),
                ],
              ),
              const SizedBox(height: AuraSpacing.xs),
              Align(alignment: AlignmentDirectional.centerStart, child: status),
              where,
            ],
          ),
        ),
      ),
    );
  }
}

/// `shop · GitHub`: the parts that are known, or no line at all.
class _PlaceLine extends StatelessWidget {
  const _PlaceLine(this.parts);

  final List<String> parts;

  @override
  Widget build(BuildContext context) {
    if (parts.isEmpty) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: AuraSpacing.xs),
      child: Text(
        parts.join(' · '),
        key: const ValueKey('code-card-place'),
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
      ),
    );
  }
}

/// Where a session works: the folder and the person's computer, the repository and GitHub or the
/// cloud, or what the desktop app reports of its own.
class _SessionPlace extends ConsumerWidget {
  const _SessionPlace(this.session);

  final EngineerSession session;

  @override
  Widget build(BuildContext context, WidgetRef ref) => _PlaceLine(sessionPlace(context.l10n, ref, session));
}

/// The parts of a session's place, in words, from what is known of it.
List<String> sessionPlace(AppLocalizations l10n, WidgetRef ref, EngineerSession session) {
  bool said(String? part) => part != null && part.isNotEmpty;
  switch (session.origin) {
    case EngineerSessionOrigin.cloud:
      return [if (said(session.project)) repoShortName(session.project!), l10n.codePlaceCloud];
    case EngineerSessionOrigin.ide:
      return [
        for (final part in [session.project, session.branch]) if (said(part)) part!,
        said(session.computerName) ? session.computerName! : l10n.engineerComputerUnnamed,
      ];
    case EngineerSessionOrigin.local:
      if (session.workspaceRoot case final root?) return [folderName(root), l10n.engineerComputerUnnamed];
      final repo = ref.watch(chatRepoChoiceProvider(session.id));
      return repo == null ? const [] : [repoShortName(repo), l10n.codePlaceGithub];
  }
}
