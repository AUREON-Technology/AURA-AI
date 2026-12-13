// The IDE's projects, as the linked computers publish them, and each project's code sessions. Read
// only: the IDE owns them, so there is nothing to create here.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/design_system/components/aura_refresh_action.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/features/engineering/data/remote_sessions_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

class EngineerProjectsPage extends ConsumerStatefulWidget {
  const EngineerProjectsPage({super.key});

  @override
  ConsumerState<EngineerProjectsPage> createState() => _EngineerProjectsPageState();
}

class _EngineerProjectsPageState extends ConsumerState<EngineerProjectsPage> {
  final _search = TextEditingController();

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final async = ref.watch(remoteProjectsProvider);
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: palette.background,
        leading: sideMenuLeading(context),
        centerTitle: true,
        title: Text(l10n.engineerProjectsTitle),
        actions: [AuraRefreshAction(onRefresh: () => ref.refresh(remoteProjectsProvider.future))],
      ),
      body: async.when(
        loading: () => ListView(
          padding: const EdgeInsets.all(AuraSpacing.lg),
          physics: const NeverScrollableScrollPhysics(),
          children: const [_ProjectsSkeleton()],
        ),
        error: (e, _) => AuraFailureView(failure: AuraFailure.from(e), onRetry: () => ref.invalidate(remoteProjectsProvider)),
        data: (projects) {
          if (projects == null) return Center(child: _OldServer(l10n: l10n));
          return RefreshIndicator(
            onRefresh: () async => ref.refresh(remoteProjectsProvider.future),
            child: ListView(
              key: const Key('engineer-projects'),
              padding: const EdgeInsets.all(AuraSpacing.lg),
              children: _projectsChildren(context, projects, _search, () => setState(() {})),
            ),
          );
        },
      ),
    );
  }
}

/// The IDE's projects as a column of cards with a search box, for a page that scrolls them with
/// something else (the Engineer home's Projects tab). Says in words when there are none, and when the
/// server has no such routes.
class EngineerProjectsList extends ConsumerStatefulWidget {
  const EngineerProjectsList({super.key});

  @override
  ConsumerState<EngineerProjectsList> createState() => _EngineerProjectsListState();
}

class _EngineerProjectsListState extends ConsumerState<EngineerProjectsList> {
  final _search = TextEditingController();

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final async = ref.watch(remoteProjectsProvider);
    return async.when(
      loading: () => const _ProjectsSkeleton(),
      error: (e, _) => AuraFailureView(
        failure: AuraFailure.from(e),
        onRetry: () => ref.invalidate(remoteProjectsProvider),
      ),
      data: (projects) {
        if (projects == null) {
          return Padding(padding: const EdgeInsets.all(AuraSpacing.xl), child: Center(child: _OldServer(l10n: l10n)));
        }
        return Column(
          key: const Key('engineer-projects-list'),
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: _projectsChildren(context, projects, _search, () => setState(() {})),
        );
      },
    );
  }
}

/// The search box, then the cards, or why there are none: no projects at all, or none whose name
/// matches the search (said differently, since one needs the IDE and the other a different word).
List<Widget> _projectsChildren(
  BuildContext context,
  List<RemoteProject> projects,
  TextEditingController search,
  VoidCallback onSearch,
) {
  final l10n = context.l10n;
  final query = search.text.trim().toLowerCase();
  final shown = projects.where((p) => query.isEmpty || p.name.toLowerCase().contains(query)).toList();
  return [
    TextField(
      key: const Key('projects-search'),
      controller: search,
      onChanged: (_) => onSearch(),
      textInputAction: TextInputAction.search,
      decoration: InputDecoration(
        prefixIcon: const Icon(Icons.search),
        hintText: l10n.codeSearchProjects,
        isDense: true,
      ),
    ),
    const SizedBox(height: AuraSpacing.md),
    if (projects.isEmpty)
      AuraEmptyState(
        key: const Key('projects-none'),
        icon: Icons.folder_open_outlined,
        title: l10n.engineerProjectsNone,
        message: l10n.engineerProjectsNoneMessage,
      )
    else if (shown.isEmpty)
      AuraEmptyState(
        key: const Key('projects-no-match'),
        icon: Icons.search_off,
        title: l10n.codeNoProjectsMatch,
        message: l10n.codeNoProjectsMatchHint,
      )
    else
      for (final p in shown) ...[_ProjectCard(project: p), const SizedBox(height: AuraSpacing.sm)],
  ];
}

class _OldServer extends StatelessWidget {
  const _OldServer({required this.l10n});

  final AppLocalizations l10n;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.all(AuraSpacing.lg),
        child: Text(
          l10n.engineerProjectsOldServer,
          key: const Key('projects-old-server'),
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: AuraPalette.of(context).textSecondary),
        ),
      );
}

/// Cards shaped like the projects while they load.
class _ProjectsSkeleton extends StatelessWidget {
  const _ProjectsSkeleton();

  @override
  Widget build(BuildContext context) => Column(
        key: const Key('projects-loading'),
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const AuraSkeleton(height: 44, borderRadius: BorderRadius.all(Radius.circular(AuraRadius.md))),
          const SizedBox(height: AuraSpacing.md),
          for (var i = 0; i < 3; i++) ...[
            const AuraSkeleton(height: 92, borderRadius: BorderRadius.all(Radius.circular(AuraRadius.lg))),
            const SizedBox(height: AuraSpacing.sm),
          ],
        ],
      );
}

/// "Updated just now", "Updated 4 min ago", "Updated 3:05 PM", "Updated yesterday", or the date.
/// [now] is for tests.
@visibleForTesting
String projectUpdated(BuildContext context, DateTime at, {DateTime? now}) {
  final l10n = context.l10n;
  final locale = Localizations.localeOf(context).toString();
  final today = now ?? DateTime.now();
  final local = at.toLocal();
  final ago = today.difference(local);
  if (ago.inMinutes < 1) return l10n.codeProjectUpdatedJustNow;
  if (ago.inMinutes < 60) return l10n.codeProjectUpdated(l10n.engineerMinutesAgo(ago.inMinutes));
  final days = DateTime(today.year, today.month, today.day).difference(DateTime(local.year, local.month, local.day)).inDays;
  if (days <= 0) return l10n.codeProjectUpdated(DateFormat.jm(locale).format(local));
  if (days == 1) return l10n.codeProjectUpdatedYesterday;
  return l10n.codeProjectUpdated(DateFormat.MMMd(locale).format(local));
}

class _ProjectCard extends StatelessWidget {
  const _ProjectCard({required this.project});

  final RemoteProject project;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final last = project.lastActivity;
    final facts = [
      if (project.fileCount != null) l10n.engineerProjectFiles(project.fileCount!),
      l10n.engineerProjectSessions(project.sessionCount),
      if (project.branch != null) project.branch!,
      if (last != null) projectUpdated(context, last),
    ].join(' · ');
    final where = [
      if (project.desktopName != null) project.desktopName!,
      if (!project.online) l10n.engineerProjectOffline,
    ].join(' · ');
    return AuraCard(
      key: Key('project-${project.linkId}-${project.projectId}'),
      padding: const EdgeInsets.all(AuraSpacing.md),
      onTap: () => context.push(
        '/engineer-projects/${Uri.encodeComponent(project.linkId)}/${Uri.encodeComponent(project.projectId)}',
        extra: project.name,
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            key: Key('project-tile-${project.projectId}'),
            width: 40,
            height: 40,
            decoration: BoxDecoration(
              color: palette.surfaceVariant,
              borderRadius: BorderRadius.circular(AuraRadius.md),
            ),
            child: Icon(Icons.folder_outlined, size: 20, color: palette.brandOnSurfaceText),
          ),
          const SizedBox(width: AuraSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(project.name, style: text.titleMedium, maxLines: 2, overflow: TextOverflow.ellipsis),
                if (where.isNotEmpty)
                  Text(
                    where,
                    style: text.bodyMedium?.copyWith(color: project.online ? palette.textSecondary : palette.warning),
                  ),
                const SizedBox(height: AuraSpacing.xs),
                Text(facts, key: Key('facts-${project.projectId}'), style: text.bodySmall?.copyWith(color: palette.textSecondary)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class EngineerProjectPage extends ConsumerWidget {
  const EngineerProjectPage({super.key, required this.linkId, required this.projectId, this.name});

  final String linkId;
  final String projectId;
  final String? name;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final async = ref.watch(remoteProjectSessionsProvider((linkId, projectId)));
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(backgroundColor: palette.background, title: Text(name ?? l10n.engineerProjectsTitle)),
      body: async.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => AuraFailureView(
          failure: AuraFailure.from(e),
          onRetry: () => ref.invalidate(remoteProjectSessionsProvider((linkId, projectId))),
        ),
        data: (sessions) => sessions.isEmpty
            ? Center(child: Text(l10n.engineerProjectNoSessions, key: const Key('project-no-sessions')))
            : ListView(
                key: const Key('project-sessions'),
                padding: const EdgeInsets.all(AuraSpacing.lg),
                children: [
                  for (final s in sessions)
                    ListTile(
                      key: Key('session-${s.sessionId}'),
                      title: Text(s.title.isEmpty ? l10n.engineerRemoteSession : s.title),
                      subtitle: Text([
                        switch (s.status) {
                          RemoteSessionStatus.running => l10n.engineerRemoteStatusRunning,
                          RemoteSessionStatus.waitingApproval => l10n.engineerRemoteStatusWaiting,
                          RemoteSessionStatus.done => l10n.engineerRemoteStatusDone,
                          RemoteSessionStatus.failed => l10n.engineerRemoteStatusFailed,
                        },
                        if (s.updatedAt != null) DateFormat.MMMd().add_jm().format(s.updatedAt!),
                      ].join(' · ')),
                      trailing: s.filesChanged > 0 ? Text(l10n.engineerChangeCounts(s.added, s.removed)) : null,
                      onTap: () => context.push('/engineer-remote-session/${Uri.encodeComponent(s.sessionId)}'),
                    ),
                ],
              ),
      ),
    );
  }
}
