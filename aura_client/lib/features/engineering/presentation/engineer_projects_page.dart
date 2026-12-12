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
        title: Text(l10n.engineerProjectsTitle),
        actions: [AuraRefreshAction(onRefresh: () => ref.refresh(remoteProjectsProvider.future))],
      ),
      body: async.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => AuraFailureView(failure: AuraFailure.from(e), onRetry: () => ref.invalidate(remoteProjectsProvider)),
        data: (projects) {
          if (projects == null) return Center(child: Text(l10n.engineerProjectsOldServer, key: const Key('projects-old-server')));
          final query = _search.text.trim().toLowerCase();
          final shown = projects.where((p) => query.isEmpty || p.name.toLowerCase().contains(query)).toList();
          return RefreshIndicator(
            onRefresh: () async => ref.refresh(remoteProjectsProvider.future),
            child: ListView(
              key: const Key('engineer-projects'),
              padding: const EdgeInsets.all(AuraSpacing.lg),
              children: [
                TextField(
                  key: const Key('projects-search'),
                  controller: _search,
                  onChanged: (_) => setState(() {}),
                  decoration: const InputDecoration(prefixIcon: Icon(Icons.search)),
                ),
                const SizedBox(height: AuraSpacing.md),
                if (projects.isEmpty) ...[
                  Text(l10n.engineerProjectsNone, key: const Key('projects-none'), style: Theme.of(context).textTheme.titleSmall),
                  Text(l10n.engineerProjectsNoneMessage, style: TextStyle(color: palette.textSecondary)),
                ] else if (shown.isEmpty)
                  Text(l10n.engineerNoSessionsMatch)
                else
                  for (final p in shown) ...[_ProjectCard(project: p), const SizedBox(height: AuraSpacing.sm)],
              ],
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
    final palette = AuraPalette.of(context);
    final async = ref.watch(remoteProjectsProvider);
    return async.when(
      loading: () => const Padding(padding: EdgeInsets.all(AuraSpacing.xl), child: Center(child: CircularProgressIndicator())),
      error: (e, _) => AuraFailureView(
        failure: AuraFailure.from(e),
        onRetry: () => ref.invalidate(remoteProjectsProvider),
      ),
      data: (projects) {
        if (projects == null) {
          return Padding(
            padding: const EdgeInsets.all(AuraSpacing.xl),
            child: Center(child: Text(l10n.engineerProjectsOldServer, key: const Key('projects-old-server'))),
          );
        }
        final query = _search.text.trim().toLowerCase();
        final shown = projects.where((p) => query.isEmpty || p.name.toLowerCase().contains(query)).toList();
        return Column(
          key: const Key('engineer-projects-list'),
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            TextField(
              key: const Key('projects-search'),
              controller: _search,
              onChanged: (_) => setState(() {}),
              decoration: const InputDecoration(prefixIcon: Icon(Icons.search), isDense: true),
            ),
            const SizedBox(height: AuraSpacing.md),
            if (projects.isEmpty) ...[
              Text(l10n.engineerProjectsNone, key: const Key('projects-none'), style: Theme.of(context).textTheme.titleSmall),
              Text(l10n.engineerProjectsNoneMessage, style: TextStyle(color: palette.textSecondary)),
            ] else if (shown.isEmpty)
              Text(l10n.engineerNoSessionsMatch)
            else
              for (final p in shown) ...[_ProjectCard(project: p), const SizedBox(height: AuraSpacing.sm)],
          ],
        );
      },
    );
  }
}

class _ProjectCard extends StatelessWidget {
  const _ProjectCard({required this.project});

  final RemoteProject project;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final facts = [
      if (project.fileCount != null) l10n.engineerProjectFiles(project.fileCount!),
      l10n.engineerProjectSessions(project.sessionCount),
      if (project.branch != null) project.branch!,
    ].join(' · ');
    return InkWell(
      key: Key('project-${project.linkId}-${project.projectId}'),
      onTap: () => context.push(
        '/engineer-projects/${Uri.encodeComponent(project.linkId)}/${Uri.encodeComponent(project.projectId)}',
        extra: project.name,
      ),
      child: AuraCard(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(project.name, style: Theme.of(context).textTheme.titleSmall),
          Text(
            [if (project.desktopName != null) project.desktopName!, if (!project.online) l10n.engineerProjectOffline].join(' · '),
            style: TextStyle(color: project.online ? palette.textSecondary : palette.warning),
          ),
          Text(facts, key: Key('facts-${project.projectId}'), style: TextStyle(color: palette.textSecondary)),
        ]),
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
