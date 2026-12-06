import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart' show DateFormat;

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/design_system/components/aura_refresh_action.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/notifications/push_registrar.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart' show AgentInfo, agentsProvider;
import 'package:aura_client/l10n/l10n.dart';

import '../data/agent_task_repository.dart';
import '../data/cloud_sessions_repository.dart';
import '../data/engineer_sessions.dart';
import 'agent_tasks_page.dart' show agentTaskStatusLabel;
import 'cloud_refusal.dart';
import 'cloud_session_page.dart' show CloudSessionStart;
import 'engineer_session_page.dart';
import 'engineer_session_status.dart';
import 'new_session_sheet.dart';

/// The Engineer tab: the person's code sessions, the builds still in progress, and a menu with
/// everything else the tab offers.
class EngineerHomePage extends ConsumerStatefulWidget {
  const EngineerHomePage({super.key, @visibleForTesting this.isWeb = kIsWeb});

  /// Whether to lay out as the web build does on a wide window: the list beside the open
  /// session. A parameter only so a test can ask the web's answer on the test host.
  final bool isWeb;

  @override
  ConsumerState<EngineerHomePage> createState() => _EngineerHomePageState();
}

class _EngineerHomePageState extends ConsumerState<EngineerHomePage> {
  final _search = TextEditingController();
  bool _showArchived = false;
  bool _sheetOpen = false;

  /// The session in the pane beside the list (wide web only).
  String? _selected;
  NewSessionRequest? _selectedStart;
  bool _split = false;

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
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

  /// Opens (creating it if need be) the cloud session bound to [repo]. A repository has at most one
  /// open session: when it already had one, that one opens with the new message in its box rather
  /// than sent, and the person is told.
  Future<void> _openCloud(String repo, String message) async {
    final l10n = context.l10n;
    final CloudSession session;
    try {
      session = await ref.read(cloudSessionsClientProvider).create(repo);
    } catch (e) {
      if (!mounted) return;
      AuraSnackbar.show(context,
          message: cloudRefusalTextFor(l10n, e) ?? l10n.engineerCloudCreateFailed, kind: AuraSnackbarKind.error);
      return;
    }
    if (!mounted) return;
    if (!session.created) AuraSnackbar.show(context, message: l10n.engineerCloudExistingSession(session.repo));
    unawaited(context.push('/engineer-cloud-session/${session.sessionId}',
        extra: CloudSessionStart(message: message, send: session.created)));
  }

  Future<void> _newSession() async {
    // A second tap while the sheet is opening must not stack another.
    if (_sheetOpen) return;
    _sheetOpen = true;
    try {
      final start = await showNewSessionSheet(context);
      if (start == null || !mounted) return;
      // The alerts prompt is asked here, when a first session is started, never at launch.
      unawaited(ref.read(pushRegistrarProvider).enable());
      final repo = start.cloudRepo;
      if (repo != null) {
        await _openCloud(repo, start.message);
        return;
      }
      _open('session_${DateTime.now().millisecondsSinceEpoch}', start: start);
    } finally {
      _sheetOpen = false;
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
        appBar: AppBar(backgroundColor: palette.background, title: Text(l10n.settingsEngineerTitle)),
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

    final folders = ref.watch(hostFoldersProvider);
    // With no way to reach the server, starting a session would only fail.
    final canStart = !(folders.hasError && !folders.isLoading);

    // The bar with the title, the refresh button, the menu and "new". Beside the open session the
    // list owns it (over its own column), so the session's bar sits level with it instead of a
    // second one stacking under a full-width one.
    PreferredSizeWidget bar() => AppBar(
          backgroundColor: palette.background,
          title: Text(l10n.settingsEngineerTitle),
          actions: [
            AuraRefreshAction(isWeb: widget.isWeb, onRefresh: _refresh),
            _menu(l10n, palette),
            IconButton(
              key: const ValueKey('engineer-new-session'),
              tooltip: l10n.engineerNewSession,
              icon: const Icon(Icons.add),
              onPressed: canStart ? _newSession : null,
            ),
          ],
        );

    return LayoutBuilder(
      builder: (context, box) {
        _split = masterDetailSplits(box.maxWidth, isWeb: widget.isWeb);
        final list = _list(folders, canStart: canStart);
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
  }

  Widget _menu(AppLocalizations l10n, AuraPalette palette) {
    PopupMenuEntry<String> entry(String name, String label, String route) => PopupMenuItem<String>(
          key: ValueKey('engineer-menu-$name'),
          value: route,
          child: Text(label),
        );
    return PopupMenuButton<String>(
      tooltip: l10n.engineerMore,
      icon: const Icon(Icons.more_horiz),
      onSelected: (route) => unawaited(context.push(route)),
      itemBuilder: (context) => [
        entry('remote-control', l10n.engineerMenuRemoteControl, '/engineer-remote-control'),
        entry('projects', l10n.engineerProjectsTitle, '/engineer-projects'),
        entry('new-build', l10n.newProjectTitle, '/engineer-tasks/new'),
        entry('builds', l10n.agentTasksTitle, '/engineer-tasks'),
        entry('activity', l10n.engineerActivityTitle, '/engineer-activity'),
        entry('run-history', l10n.engineerMenuRunHistory, '/engineer-runs'),
        entry('workspaces', l10n.engineerCloudWorkspacesTitle, '/engineer-workspaces'),
        entry('usage', l10n.engineerMenuUsage, '/usage'),
        entry('github', l10n.engineerMenuGithub, '/github-connect'),
        entry('preferences', l10n.engineerMenuPreferences, '/engineer-preferences'),
        entry('daemon', l10n.engineerMenuDaemon, '/engineer-daemon'),
        entry('notifications', l10n.engineerMenuNotifications, '/engineer-notifications'),
      ],
    );
  }

  Widget _list(AsyncValue<HostFolders> folders, {required bool canStart}) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final sessionsAsync = ref.watch(engineerSessionsProvider);
    final builds = groupProjects(ref.watch(agentTasksProvider).asData?.value ?? const <AgentTask>[])
        .where((b) => b.inProgress)
        .toList();
    final query = _search.text.trim().toLowerCase();
    bool matches(String text) => query.isEmpty || text.toLowerCase().contains(query);

    final all = sessionsAsync.value ?? const <EngineerSession>[];
    final found = all.where((s) => matches(s.title ?? l10n.engineerUntitledSession)).toList();
    final open = found.where((s) => !s.archived).toList();
    final needsYou = open.where((s) => s.status == EngineerSessionStatus.needsApproval).toList();
    final running = open.where((s) => s.status == EngineerSessionStatus.running).toList();
    final earlier = open
        .where((s) =>
            s.status != EngineerSessionStatus.needsApproval && s.status != EngineerSessionStatus.running)
        .toList();
    final archived = found.where((s) => s.archived).toList();
    final shownBuilds = builds.where((b) => matches(b.goal)).toList();
    bool waits(AgentProject b) => const {'awaiting_approval', 'plan_ready'}.contains(b.latest.status);

    // What needs the person comes first, then what is running.
    final active = <Widget>[
      for (final s in needsYou) _sessionCard(s),
      for (final b in shownBuilds.where(waits)) _buildCard(b),
      for (final s in running) _sessionCard(s),
      for (final b in shownBuilds.where((b) => !waits(b))) _buildCard(b),
    ];

    final nothing = all.isEmpty && builds.isEmpty;
    final noMatch = !nothing && active.isEmpty && earlier.isEmpty && (!_showArchived || archived.isEmpty);

    return RefreshIndicator(
      onRefresh: _refresh,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(AuraSpacing.md),
        children: [
          _computerLine(folders),
          const SizedBox(height: AuraSpacing.sm),
          TextField(
            key: const ValueKey('engineer-search'),
            controller: _search,
            onChanged: (_) => setState(() {}),
            decoration: InputDecoration(
              prefixIcon: const Icon(Icons.search),
              hintText: l10n.engineerSearchSessions,
              isDense: true,
            ),
          ),
          const SizedBox(height: AuraSpacing.md),
          if (sessionsAsync.hasError)
            AuraFailureView(failure: AuraFailure.from(sessionsAsync.error!))
          else if (sessionsAsync.isLoading && !sessionsAsync.hasValue)
            Padding(
              padding: const EdgeInsets.all(AuraSpacing.xl),
              child: Center(child: CircularProgressIndicator(color: palette.brand)),
            )
          else if (nothing)
            AuraEmptyState(
              icon: Icons.code_outlined,
              title: l10n.engineerNoSessionsTitle,
              message: l10n.engineerNoSessionsMessage,
              actionLabel: canStart ? l10n.engineerNewSession : null,
              onAction: canStart ? _newSession : null,
            )
          else if (noMatch)
            Padding(
              padding: const EdgeInsets.all(AuraSpacing.xl),
              child: Center(
                child: Text(l10n.engineerNoSessionsMatch, style: TextStyle(color: palette.textSecondary)),
              ),
            ),
          if (active.isNotEmpty) ...[AuraSectionHeader(title: l10n.engineerSectionActive), ...active],
          if (earlier.isNotEmpty) ...[
            AuraSectionHeader(title: l10n.engineerSectionEarlier),
            for (final s in earlier) _sessionCard(s),
          ],
          if (all.any((s) => s.archived)) ...[
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: TextButton(
                onPressed: () => setState(() => _showArchived = !_showArchived),
                child: Text(_showArchived ? l10n.engineerHideArchived : l10n.engineerShowArchived),
              ),
            ),
            if (_showArchived)
              for (final s in archived) _sessionCard(s),
          ],
        ],
      ),
    );
  }

  /// What the person's computer allows right now, in words.
  Widget _computerLine(AsyncValue<HostFolders> folders) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final (String? words, Color color) = folders.hasError && !folders.isLoading
        ? (l10n.engineerDesktopCheckFailed, palette.danger)
        : switch (folders.value?.state) {
            HostFoldersState.available => (l10n.engineerComputerConnected, palette.success),
            HostFoldersState.noFolders => (l10n.engineerDesktopNoFolders, palette.warning),
            HostFoldersState.remoteControlOff => (l10n.engineerDesktopRemoteOff, palette.warning),
            HostFoldersState.notConnected => (l10n.engineerDesktopNotConnected, palette.textSecondary),
            null => (null, palette.textSecondary),
          };
    if (words == null) return const SizedBox.shrink();
    return Row(
      children: [
        Icon(Icons.computer_outlined, size: 16, color: color),
        const SizedBox(width: AuraSpacing.sm),
        Expanded(child: Text(words, style: TextStyle(fontSize: 12, color: palette.textSecondary))),
      ],
    );
  }

  Widget _sessionCard(EngineerSession session) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final text = Theme.of(context).textTheme;
    final folder = session.workspaceRoot;
    return Padding(
      key: ValueKey('engineer-session-card-${session.id}'),
      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
      child: Semantics(
        selected: _split && _selected == session.id,
        child: AuraCard(
          onTap: () => _open(session.id),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  EngineerStatusLabel(session.status),
                  const SizedBox(width: AuraSpacing.sm),
                  Expanded(
                    child: Text(
                      _when(session.updatedAt),
                      textAlign: TextAlign.end,
                      style: text.labelSmall?.copyWith(color: palette.textSecondary),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: AuraSpacing.xs),
              Text(
                session.title ?? l10n.engineerUntitledSession,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: text.bodyMedium?.copyWith(fontWeight: FontWeight.w600),
              ),
              if (folder != null)
                Text(
                  l10n.engineerOnComputer(_folderName(folder)),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: text.bodySmall?.copyWith(color: palette.textSecondary),
                ),
              if (session.lastCommand case final command?)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.xs),
                  // A command, and the terminal mark before it, read left to right whatever
                  // the app language.
                  child: Directionality(
                    textDirection: TextDirection.ltr,
                    child: Row(
                      children: [
                        Icon(Icons.terminal, size: 14, color: palette.textSecondary),
                        const SizedBox(width: AuraSpacing.xs),
                        Expanded(
                          child: Text(
                            command,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: AuraTypography.code(palette, color: palette.textSecondary, fontSize: 12),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildCard(AgentProject build) {
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    return Padding(
      key: ValueKey('engineer-build-card-${build.latest.id}'),
      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
      child: AuraCard(
        onTap: () => unawaited(context.push('/engineer-tasks/${build.latest.id}')),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.construction_outlined, size: 13, color: palette.warning),
                const SizedBox(width: 4),
                Flexible(
                  child: Text(
                    agentTaskStatusLabel(context.l10n, build.latest.status),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: text.labelSmall?.copyWith(color: palette.warning, fontWeight: FontWeight.w600),
                  ),
                ),
              ],
            ),
            const SizedBox(height: AuraSpacing.xs),
            Text(
              build.goal,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: text.bodyMedium?.copyWith(fontWeight: FontWeight.w600),
            ),
          ],
        ),
      ),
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

  static String _folderName(String path) {
    final parts = path.split(RegExp(r'[\\/]+')).where((p) => p.isNotEmpty).toList();
    return parts.isEmpty ? path : parts.last;
  }
}
