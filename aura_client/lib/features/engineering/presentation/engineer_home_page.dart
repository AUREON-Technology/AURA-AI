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
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/core/notifications/push_registrar.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart' show AgentInfo, agentsProvider;
import 'package:aura_client/l10n/l10n.dart';

import '../data/agent_task_repository.dart';
import '../data/cloud_sessions_repository.dart';
import '../data/engineer_sessions.dart';
import '../data/host_devices_repository.dart';
import 'agent_tasks_page.dart' show agentTaskStatusLabel;
import 'cloud_refusal.dart';
import 'cloud_session_page.dart' show CloudSessionStart;
import 'engineer_projects_page.dart' show EngineerProjectsList;
import 'agent_activity_center_page.dart' show kAgentActivityPath;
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

enum _HomeTab { sessions, projects }

class _EngineerHomePageState extends ConsumerState<EngineerHomePage> {
  final _search = TextEditingController();
  _HomeTab _tab = _HomeTab.sessions;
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

    final folders = ref.watch(hostFoldersProvider);
    // With no way to reach the server, starting a session would only fail.
    final canStart = !(folders.hasError && !folders.isLoading);

    // The bar with the title, the refresh button, the menu and "new". Beside the open session the
    // list owns it (over its own column), so the session's bar sits level with it instead of a
    // second one stacking under a full-width one.
    PreferredSizeWidget bar() => AppBar(
          backgroundColor: palette.background,
          leading: sideMenuLeading(context),
          title: Text(l10n.sideMenuCode),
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
    refreshEngineerSessions(ref);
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
        entry('describe-task', l10n.voiceTaskTitle, '/engineer-tasks/describe'),
        entry('builds', l10n.agentTasksTitle, '/engineer-tasks'),
        entry('agent-activity', l10n.agentActivityTitle, kAgentActivityPath),
        entry('activity', l10n.engineerActivityTitle, '/engineer-activity'),
        entry('run-history', l10n.engineerMenuRunHistory, '/engineer-runs'),
        entry('background-tasks', l10n.engineerMenuBackgroundTasks, '/engineer-subtasks'),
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
    final sessionsAsync = ref.watch(engineerHomeSessionsProvider);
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
          _tabs(),
          const SizedBox(height: AuraSpacing.md),
          if (_tab == _HomeTab.projects)
            const EngineerProjectsList()
          else ...[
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
            AuraFailureView(failure: AuraFailure.from(sessionsAsync.error!), onRetry: () => unawaited(_refresh()))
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
          if (active.isNotEmpty) ...[AuraSectionHeader(title: l10n.engineerSectionActive, overline: true), ...active],
          if (earlier.isNotEmpty) ...[
            AuraSectionHeader(title: l10n.engineerSectionEarlier, overline: true),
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
        ],
      ),
    );
  }

  Widget _tabs() => SegmentedButton<_HomeTab>(
        key: const ValueKey('engineer-home-tabs'),
        showSelectedIcon: false,
        segments: [
          ButtonSegment(value: _HomeTab.sessions, label: Text(context.l10n.engineerTabSessions)),
          ButtonSegment(value: _HomeTab.projects, label: Text(context.l10n.engineerTabProjects)),
        ],
        selected: {_tab},
        onSelectionChanged: (picked) => setState(() => _tab = picked.first),
      );

  /// The computer line: its name and whether it is online, how many are when there are several,
  /// an offer to pair when none is; tapping it opens Remote Control. What the computer allows
  /// (control off, no folders, check failed) follows in words. A server without the paired-computers
  /// route, or a list still loading, shows only the latter, as before.
  Widget _computerLine(AsyncValue<HostFolders> folders) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final (String? allows, Color allowsColor) = folders.hasError && !folders.isLoading
        ? (l10n.engineerDesktopCheckFailed, palette.danger)
        : switch (folders.value?.state) {
            HostFoldersState.available => (l10n.engineerComputerConnected, palette.success),
            HostFoldersState.noFolders => (l10n.engineerDesktopNoFolders, palette.warning),
            HostFoldersState.remoteControlOff => (l10n.engineerDesktopRemoteOff, palette.warning),
            HostFoldersState.notConnected => (l10n.engineerDesktopNotConnected, palette.textSecondary),
            null => (null, palette.textSecondary),
          };
    final paired = ref.watch(pairedComputersProvider).value;
    final computers = paired != null && paired.supported ? paired.computers : null;
    final connected = folders.value?.state != null && folders.value?.state != HostFoldersState.notConnected;

    String? name;
    Color nameColor = palette.textSecondary;
    var offerPairing = false;
    if (computers != null) {
      final online = computers.where((c) => c.online).length;
      if (computers.isEmpty) {
        // A computer that is connected though none is paired (this very computer) is not "none".
        offerPairing = !connected;
        name = offerPairing ? l10n.engineerComputerNonePaired : null;
      } else if (computers.length == 1) {
        final one = computers.single;
        final label = one.name ?? l10n.engineerComputerUnnamed;
        name = one.online ? l10n.engineerComputerOnline(label) : l10n.engineerComputerOffline(label);
        nameColor = one.online ? palette.success : palette.textSecondary;
      } else {
        name = l10n.engineerComputersOnline(online, computers.length);
        nameColor = online > 0 ? palette.success : palette.textSecondary;
      }
    }
    // The line that names the computer says "connected" already; only a problem is added to it.
    final showAllows = allows != null && !(name != null && folders.value?.state == HostFoldersState.available);
    if (name == null && !showAllows) return const SizedBox.shrink();
    final text = Theme.of(context).textTheme;
    return InkWell(
      key: const ValueKey('engineer-computer-line'),
      onTap: () => unawaited(context.push('/engineer-remote-control')),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(Icons.computer_outlined, size: 16, color: name != null ? nameColor : allowsColor),
            const SizedBox(width: AuraSpacing.sm),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (name != null)
                    Text(name, key: const ValueKey('engineer-computer-name'), style: text.bodySmall?.copyWith(color: palette.textPrimary)),
                  if (showAllows)
                    Text(allows, style: TextStyle(fontSize: 12, color: palette.textSecondary)),
                  if (offerPairing)
                    Text(
                      l10n.engineerComputerPairOffer,
                      key: const ValueKey('engineer-computer-pair'),
                      style: text.bodySmall?.copyWith(color: palette.brandOnSurfaceText, fontWeight: FontWeight.w600),
                    ),
                ],
              ),
            ),
            Icon(Icons.chevron_right, size: 18, color: palette.textSecondary),
          ],
        ),
      ),
    );
  }

  Widget _sessionCard(EngineerSession session) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final text = Theme.of(context).textTheme;
    final folder = session.workspaceRoot;
    final meta = [session.project, session.branch, session.computerName].whereType<String>().where((p) => p.isNotEmpty).join(' · ');
    return Padding(
      key: ValueKey('engineer-session-card-${session.id}'),
      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
      child: Semantics(
        selected: _split && _selected == session.id,
        child: AuraCard(
          onTap: () => _openSession(session),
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
                style: text.titleMedium,
              ),
              // "project · branch" (and the computer, for an IDE session) under the title for
              // every session that has them; the Cloud / IDE badge only where it is not a chat
              // on this device.
              if (session.origin != EngineerSessionOrigin.local || meta.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Row(children: [
                    if (session.origin != EngineerSessionOrigin.local) ...[
                      _OriginBadge(session.origin),
                      if (meta.isNotEmpty) const SizedBox(width: AuraSpacing.sm),
                    ],
                    if (meta.isNotEmpty)
                      Expanded(
                        child: Text(
                          meta,
                          key: ValueKey('engineer-session-meta-${session.id}'),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: text.bodyMedium?.copyWith(color: palette.textSecondary),
                        ),
                      ),
                  ]),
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

/// "Cloud" or "IDE": where a session that is not a chat on this device runs. Words, not colour.
class _OriginBadge extends StatelessWidget {
  const _OriginBadge(this.origin);

  final EngineerSessionOrigin origin;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final (icon, label) = switch (origin) {
      EngineerSessionOrigin.cloud => (Icons.cloud_outlined, l10n.engineerBadgeCloud),
      _ => (Icons.desktop_windows_outlined, l10n.engineerBadgeIde),
    };
    return Container(
      key: ValueKey('engineer-badge-${origin.name}'),
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 2),
      decoration: BoxDecoration(
        border: Border.all(color: palette.border),
        borderRadius: BorderRadius.circular(AuraRadius.sm),
      ),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        Icon(icon, size: 12, color: palette.textSecondary),
        const SizedBox(width: 4),
        Text(label, style: Theme.of(context).textTheme.labelSmall?.copyWith(color: palette.textSecondary)),
      ]),
    );
  }
}
