/// Source Control (Git) panel for Desktop IDE (D5), with the Engineer's "Agent tasks" at its foot.
///
/// Sidebar panel shown in the primary sidebar when `ActivityBar`'s "Source Control" item is
/// selected (`desktop_shell.dart`'s switch on `LayoutState.primarySidebarPanel`). Reads/writes
/// through `gitNotifierProvider`, which talks to `aura_hostd`'s `/git/*` routes
/// (`git_service.dart`) -- entirely separate from the agent-facing terminal/approval surface, per
/// D5's design decision 1 (a human's own click here is the consent).
library;

import 'dart:math' as math;

import 'package:aura_client/desktop/host/host_access.dart';
import 'package:flutter/material.dart';
import 'package:aura_client/desktop/git/git_graph_layout.dart';
import 'package:aura_client/desktop/git/git_graph_view.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/control_center/agent_tasks_section.dart';
import 'package:aura_client/desktop/git/git_diff_page.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/l10n/l10n.dart';

class GitPanel extends ConsumerStatefulWidget {
  const GitPanel({super.key});

  @override
  ConsumerState<GitPanel> createState() => _GitPanelState();
}

class _GitPanelState extends ConsumerState<GitPanel> {
  final _messageController = TextEditingController();
  final _branchController = TextEditingController();
  String? _refreshedForKey;
  bool _historyExpanded = false;

  @override
  void dispose() {
    _messageController.dispose();
    _branchController.dispose();
    super.dispose();
  }

  void _maybeRefresh(String workspaceId, String rootPath) {
    final key = '$workspaceId::$rootPath';
    if (_refreshedForKey == key) return;
    _refreshedForKey = key;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) ref.read(gitNotifierProvider.notifier).refresh(workspaceId, rootPath);
    });
  }

  void _openDiff(BuildContext context, String path, GitDiffScope scope) {
    Navigator.of(context).push(MaterialPageRoute<void>(
      builder: (_) => GitDiffPage(filePath: path, scope: scope),
    ));
  }

  Future<void> _checkout(GitBranch branch) async {
    if (branch.name == ref.read(gitNotifierProvider).branch) return;
    await ref.read(gitNotifierProvider.notifier).checkout(branch.checkoutName);
  }

  /// Lets the human merge another branch into whatever is checked out -- the manual counterpart to
  /// `mergeTask`'s agent-worktree merge, which this panel never had (2026-09-25 audit follow-up).
  /// A simple picker rather than [AuraDialog]'s single-child shape, since this needs to list and
  /// select among [GitState.branches] rather than collect one text field.
  Future<void> _showMergeDialog() async {
    final git = ref.read(gitNotifierProvider);
    final candidates = git.branches.where((b) => b.name != git.branch).toList();
    if (candidates.isEmpty) return;
    final chosen = await showDialog<GitBranch>(
      context: context,
      builder: (dialogContext) => SimpleDialog(
        title: Text(dialogContext.l10n.gitMergeDialogTitle),
        children: [
          for (final branch in candidates)
            SimpleDialogOption(
              onPressed: () => Navigator.of(dialogContext).pop(branch),
              child: Text(branch.isRemote ? dialogContext.l10n.gitRemoteBranch(branch.name) : branch.name),
            ),
        ],
      ),
    );
    if (chosen == null || !mounted) return;
    await ref.read(gitNotifierProvider.notifier).mergeBranch(chosen.checkoutName);
  }

  void _openConflictedFile(String path) {
    final workspace = ref.read(workspaceNotifierProvider).activeWorkspace;
    if (workspace == null) return;
    ref.read(editorNotifierProvider.notifier).openTab(tabId: path, path: path, workspaceId: workspace.id);
  }

  Future<void> _showCreateBranchDialog() async {
    _branchController.clear();
    final name = await AuraDialog.show<String>(
      context: context,
      title: context.l10n.gitCreateBranchTitle,
      child: AuraTextField(controller: _branchController, hintText: context.l10n.gitBranchNameHint),
      confirmLabel: context.l10n.explorerCreate,
      cancelLabel: context.l10n.cancel,
      onConfirm: () => Navigator.of(context).pop(_branchController.text.trim()),
    );
    if (name == null || name.isEmpty || !mounted) return;
    await ref.read(gitNotifierProvider.notifier).checkout(name, create: true);
  }

  /// "Publish branch" (decision D-01): reads the remotes, has the person confirm which remote the
  /// checked-out branch goes to (named in the dialog; a choice when there are several), then
  /// pushes it there and makes it the branch's upstream. Nothing is sent until they confirm.
  Future<void> _publishBranch() async {
    final notifier = ref.read(gitNotifierProvider.notifier);
    final branch = ref.read(gitNotifierProvider).branch;
    if (branch == null) return;
    final remotes = await notifier.loadRemotes();
    if (remotes == null || remotes.isEmpty || !mounted) return;
    final remote = await _confirmPublish(branch, remotes);
    if (remote == null || !mounted) return;
    await notifier.publish(remote);
  }

  /// The confirmation: one remote is named in the question; several are a radio choice (the first
  /// pre-selected, `origin` when there is one). Returns the chosen remote, or null on cancel.
  Future<String?> _confirmPublish(String branch, List<String> remotes) {
    var selected = remotes.contains('origin') ? 'origin' : remotes.first;
    return AuraDialog.show<String>(
      context: context,
      title: context.l10n.gitPublishDialogTitle,
      child: remotes.length == 1
          ? Text(context.l10n.gitPublishConfirm(branch, selected))
          : StatefulBuilder(
              builder: (context, setDialogState) => Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(context.l10n.gitPublishChooseRemote(branch)),
                  RadioGroup<String>(
                    groupValue: selected,
                    onChanged: (value) {
                      if (value != null) setDialogState(() => selected = value);
                    },
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        for (final remote in remotes) RadioListTile<String>(value: remote, title: Text(remote)),
                      ],
                    ),
                  ),
                ],
              ),
            ),
      confirmLabel: context.l10n.gitPublishAction,
      cancelLabel: context.l10n.cancel,
      onConfirm: () => Navigator.of(context).pop(selected),
    );
  }

  /// The height the git view's fixed rows and a little of the list under them (history and files)
  /// need. Given less, the view scrolls as a whole instead of overflowing.
  static const _minGitViewHeight = 488.0;
  static const _conflictHeaderHeight = 56.0;
  static const _conflictRowHeight = 44.0;

  @override
  Widget build(BuildContext context) {
    // Built here rather than inside the LayoutBuilder: it watches providers.
    final gitView = _buildGitView(context);
    return LayoutBuilder(
      builder: (context, constraints) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Expanded(child: gitView),
          // Never more than half, so the git view above stays usable however many tasks there are.
          ConstrainedBox(
            constraints: BoxConstraints(maxHeight: constraints.maxHeight / 2),
            child: const AgentTasksSection(),
          ),
        ],
      ),
    );
  }

  /// The git view, or the state that stands in for it. None of those states hides Agent tasks,
  /// which do not depend on the open workspace.
  Widget _buildGitView(BuildContext context) {
    final palette = AuraPalette.of(context);
    final workspace = ref.watch(workspaceNotifierProvider).activeWorkspace;
    final hostdRoots = ref.watch(workspaceNotifierProvider).hostdRoots;

    if (workspace == null) {
      return _Centered(text: context.l10n.gitNoWorkspace, palette: palette);
    }
    final matchingRoot = hostdRoots.where((r) => r.path == workspace.rootPath).firstOrNull;
    if (matchingRoot == null) {
      // Not "grant" outright: with the daemon down there is nothing to grant to yet.
      return HostAccessNotice(
        workspaceRoot: workspace.rootPath,
        grantMessage: context.l10n.gitGrantRequired,
        background: palette.background,
      );
    }

    _maybeRefresh(workspace.id, workspace.rootPath);
    final git = ref.watch(gitNotifierProvider);

    if (git.error != null) {
      return _Centered(
        text: git.error!,
        palette: palette,
        onRetry: () {
          _refreshedForKey = null;
          ref.read(gitNotifierProvider.notifier).refresh(workspace.id, workspace.rootPath);
        },
      );
    }

    final staged = git.files.where((f) => f.staged).toList();
    final unstaged = git.files.where((f) => !f.staged).toList();

    final minHeight = _minGitViewHeight +
        (git.conflictedFiles.isEmpty
            ? 0
            : _conflictHeaderHeight + _conflictRowHeight * git.conflictedFiles.length);

    // A Material rather than a coloured Container: the History ExpansionTile below paints its
    // background and ink splashes on the nearest Material, which a ColoredBox would hide (and
    // Flutter asserts about, in debug builds).
    return Material(
      color: palette.background,
      child: LayoutBuilder(
        builder: (context, constraints) => SingleChildScrollView(
          child: SizedBox(
            height: math.max(constraints.maxHeight, minHeight),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Padding(
                  padding: const EdgeInsets.all(AuraSpacing.md),
                  child: Row(
                    children: [
                      Icon(Icons.source_outlined, size: 16, color: palette.textSecondary),
                      const SizedBox(width: AuraSpacing.xs),
                      Expanded(child: _BranchSelector(git: git, busy: git.busy, onSelect: _checkout)),
                      if (git.ahead > 0 || git.behind > 0)
                        Text(
                          '${git.ahead > 0 ? '↑${git.ahead} ' : ''}${git.behind > 0 ? '↓${git.behind}' : ''}',
                          style: TextStyle(color: palette.textSecondary, fontSize: 12),
                        ),
                      IconButton(
                        icon: const Icon(Icons.refresh, size: 18),
                        tooltip: context.l10n.commonRefresh,
                        onPressed: () => ref.read(gitNotifierProvider.notifier).refresh(workspace.id, workspace.rootPath),
                      ),
                    ],
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
                  // Two groups that wrap: the sidebar is too narrow for all five on one line
                  // (F10), where Branch was cut off.
                  child: Wrap(
                    alignment: WrapAlignment.spaceBetween,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          _SyncButton(
                            icon: Icons.cloud_download,
                            tooltip: context.l10n.gitFetchTooltip,
                            busy: git.busy,
                            onPressed: () => ref.read(gitNotifierProvider.notifier).fetch(),
                          ),
                          _SyncButton(
                            icon: Icons.arrow_downward,
                            tooltip: context.l10n.gitPullTooltip,
                            busy: git.busy,
                            onPressed: () => ref.read(gitNotifierProvider.notifier).pull(),
                          ),
                          _SyncButton(
                            icon: Icons.arrow_upward,
                            tooltip: context.l10n.gitPushTooltip,
                            busy: git.busy,
                            onPressed: () => ref.read(gitNotifierProvider.notifier).push(),
                          ),
                        ],
                      ),
                      // Wraps too: longer labels (another language, a wider font) would not
                      // fit side by side either.
                      Wrap(
                        children: [
                          TextButton.icon(
                            icon: const Icon(Icons.call_merge, size: 16),
                            label: Text(context.l10n.gitMerge),
                            onPressed: git.busy || git.branches.length < 2 ? null : _showMergeDialog,
                          ),
                          TextButton.icon(
                            icon: const Icon(Icons.add, size: 16),
                            label: Text(context.l10n.gitBranch),
                            onPressed: git.busy ? null : _showCreateBranchDialog,
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
                // A branch with no upstream (e.g. one just created here) cannot be pushed as it is; this
                // is the way to give it one (decision D-01).
                if (git.branch != null && git.upstream == null)
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
                    child: Align(
                      alignment: AlignmentDirectional.centerStart,
                      child: Tooltip(
                        message: context.l10n.gitPublishTooltip,
                        child: TextButton.icon(
                          icon: const Icon(Icons.cloud_upload_outlined, size: 16),
                          label: Text(context.l10n.gitPublishBranch),
                          onPressed: git.busy ? null : _publishBranch,
                        ),
                      ),
                    ),
                  ),
                if (git.conflictedFiles.isNotEmpty)
                  _ConflictBanner(
                    conflictedFiles: git.conflictedFiles,
                    busy: git.busy,
                    palette: palette,
                    onOpenFile: _openConflictedFile,
                    onMarkResolved: (path) => ref.read(gitNotifierProvider.notifier).stage([path]),
                    onAbort: () => ref.read(gitNotifierProvider.notifier).abortMerge(),
                  ),
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
                  child: AuraTextField(
                    controller: _messageController,
                    hintText: context.l10n.gitCommitMessageHint,
                    maxLines: 2,
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.all(AuraSpacing.md),
                  // Listens to the message itself: typing repaints nothing else, so the button
                  // used to stay disabled until something unrelated rebuilt the panel.
                  child: ValueListenableBuilder<TextEditingValue>(
                    valueListenable: _messageController,
                    builder: (context, message, _) => AuraButton(
                      label: git.busy ? context.l10n.gitWorking : context.l10n.gitCommit,
                      expand: true,
                      onPressed: staged.isEmpty || git.busy || message.text.trim().isEmpty
                          ? null
                          : () async {
                              final committed =
                                  await ref.read(gitNotifierProvider.notifier).commit(_messageController.text.trim());
                              if (!committed || !mounted) return;
                              _messageController.clear();
                              if (_historyExpanded) {
                                await ref.read(gitNotifierProvider.notifier).loadLog(all: true);
                              }
                            },
                    ),
                  ),
                ),
                Expanded(
                  child: ListView(
                    children: [
                      if (staged.isNotEmpty)
                        _Section(
                          title: context.l10n.gitStagedChanges,
                          palette: palette,
                          trailing: TextButton(
                            onPressed: git.busy
                                ? null
                                : () => ref.read(gitNotifierProvider.notifier).unstage(staged.map((f) => f.path).toList()),
                            child: Text(context.l10n.gitUnstageAll),
                          ),
                          children: [
                            for (final file in staged)
                              _FileRow(
                                file: file,
                                palette: palette,
                                actionIcon: Icons.remove,
                                actionTooltip: context.l10n.gitUnstage,
                                onAction: git.busy ? null : () => ref.read(gitNotifierProvider.notifier).unstage([file.path]),
                                onTap: () => _openDiff(context, file.path, GitDiffScope.staged),
                              ),
                          ],
                        ),
                      if (unstaged.isNotEmpty)
                        _Section(
                          title: context.l10n.gitChanges,
                          palette: palette,
                          trailing: TextButton(
                            onPressed: git.busy ? null : () => ref.read(gitNotifierProvider.notifier).stageAll(),
                            child: Text(context.l10n.gitStageAll),
                          ),
                          children: [
                            for (final file in unstaged)
                              _FileRow(
                                file: file,
                                palette: palette,
                                actionIcon: Icons.add,
                                actionTooltip: context.l10n.gitStage,
                                onAction: git.busy ? null : () => ref.read(gitNotifierProvider.notifier).stage([file.path]),
                                onTap: () => _openDiff(context, file.path, GitDiffScope.workingTree),
                              ),
                          ],
                        ),
                      if (staged.isEmpty && unstaged.isEmpty)
                        Padding(
                          padding: const EdgeInsets.all(AuraSpacing.lg),
                          child: Text(context.l10n.gitNoChanges, style: TextStyle(color: palette.textSecondary)),
                        ),
                      // History scrolls with the file list: it has no bound of its own, and
                      // outside a scroll view a long log overflows the panel. It comes after the
                      // files, so an open history never pushes Stage All out of view.
                      ExpansionTile(
                        title: Text(
                          context.l10n.gitHistory,
                          style: TextStyle(color: palette.textSecondary, fontSize: 11, fontWeight: FontWeight.w600),
                        ),
                        tilePadding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
                        initiallyExpanded: _historyExpanded,
                        onExpansionChanged: (expanded) {
                          setState(() => _historyExpanded = expanded);
                          if (expanded && ref.read(gitNotifierProvider).commits.isEmpty) {
                            ref.read(gitNotifierProvider.notifier).loadLog(all: true);
                          }
                        },
                        children: [
                          if (git.commits.isEmpty)
                            Padding(
                              padding: const EdgeInsets.fromLTRB(AuraSpacing.md, 0, AuraSpacing.md, AuraSpacing.sm),
                              child: Align(
                                alignment: AlignmentDirectional.centerStart,
                                child: Text(context.l10n.gitNoCommits, style: TextStyle(color: palette.textDisabled, fontSize: 12)),
                              ),
                            )
                          else
                            ..._graphRows(git.commits, palette),
                        ],
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Branch switcher: a dropdown once the branch list has loaded, plain text
/// before that (or on detached HEAD). Remote-tracking entries show a
/// `(remote)` marker; picking one checks out its short name so git
/// DWIM-creates the local tracking branch (see [GitBranch.checkoutName]).
class _BranchSelector extends StatelessWidget {
  const _BranchSelector({required this.git, required this.busy, required this.onSelect});

  final GitState git;
  final bool busy;
  final ValueChanged<GitBranch> onSelect;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    const nameStyle = TextStyle(fontWeight: FontWeight.w600, fontSize: 13);
    if (git.branches.isEmpty) {
      return Text(
        git.branch ?? context.l10n.gitDetachedHead,
        overflow: TextOverflow.ellipsis,
        style: nameStyle.copyWith(color: palette.textPrimary),
      );
    }
    GitBranch? selected;
    for (final branch in git.branches) {
      if (branch.name == git.branch) selected = branch;
    }
    return DropdownButtonHideUnderline(
      child: DropdownButton<GitBranch>(
        value: selected,
        isExpanded: true,
        hint: Text(context.l10n.gitDetachedHead, style: nameStyle.copyWith(color: palette.textSecondary)),
        style: nameStyle.copyWith(color: palette.textPrimary),
        items: [
          for (final branch in git.branches)
            DropdownMenuItem(
              value: branch,
              child: Text(
                branch.isRemote ? context.l10n.gitRemoteBranch(branch.name) : branch.name,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(fontSize: 13),
              ),
            ),
        ],
        onChanged: busy
            ? null
            : (branch) {
                if (branch != null) onSelect(branch);
              },
      ),
    );
  }
}

/// Shown when [GitState.conflictedFiles] is non-empty -- the human checkout/pull/merge path's
/// resolution UI the 2026-09-25 audit found missing entirely (it existed only for the separate
/// agent-worktree merge flow in Agent tasks). Each file opens in the editor for the human to
/// resolve by hand; "Mark Resolved" just stages it (`git add`), same as the existing "Stage"
/// action elsewhere in this panel -- git itself doesn't distinguish a conflict-resolving stage
/// from any other. The merge finishes via this panel's existing Commit button once every
/// conflicted file is staged, so no separate "complete merge" action is needed here.
class _ConflictBanner extends StatelessWidget {
  const _ConflictBanner({
    required this.conflictedFiles,
    required this.busy,
    required this.palette,
    required this.onOpenFile,
    required this.onMarkResolved,
    required this.onAbort,
  });

  final List<String> conflictedFiles;
  final bool busy;
  final AuraPalette palette;
  final ValueChanged<String> onOpenFile;
  final ValueChanged<String> onMarkResolved;
  final VoidCallback onAbort;

  @override
  Widget build(BuildContext context) {
    return Container(
      color: palette.danger.withValues(alpha: 0.08),
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Icon(Icons.warning_amber_rounded, size: 16, color: palette.danger),
              const SizedBox(width: AuraSpacing.xs),
              Expanded(
                child: Text(
                  context.l10n.gitConflictCount(conflictedFiles.length),
                  style: TextStyle(color: palette.danger, fontWeight: FontWeight.w600, fontSize: 12),
                ),
              ),
              TextButton(
                onPressed: busy ? null : onAbort,
                child: Text(context.l10n.gitAbortMerge),
              ),
            ],
          ),
          for (final path in conflictedFiles)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 2),
              child: Row(
                children: [
                  Expanded(
                    child: InkWell(
                      onTap: () => onOpenFile(path),
                      child: Text(
                        path,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(color: palette.textPrimary, fontSize: 12, fontFamily: AuraTypography.monoFamily, fontFamilyFallback: AuraTypography.monoFallback),
                      ),
                    ),
                  ),
                  TextButton(
                    onPressed: busy ? null : () => onMarkResolved(path),
                    child: Text(context.l10n.gitMarkResolved, style: const TextStyle(fontSize: 11)),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class _SyncButton extends StatelessWidget {
  const _SyncButton({required this.icon, required this.tooltip, required this.busy, required this.onPressed});

  final IconData icon;
  final String tooltip;
  final bool busy;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return IconButton(
      icon: Icon(icon, size: 18, color: palette.textSecondary),
      tooltip: tooltip,
      onPressed: busy ? null : onPressed,
    );
  }
}

List<Widget> _graphRows(List<GitCommit> commits, AuraPalette palette) {
  final rows = layoutGitGraph(commits);
  final widest = rows.fold<int>(1, (m, r) => r.laneCount > m ? r.laneCount : m);
  return [for (final row in rows) _CommitRow(commit: row.commit, palette: palette, graph: row, maxLanes: widest)];
}

class _CommitRow extends StatelessWidget {
  const _CommitRow({required this.commit, required this.palette, this.graph, this.maxLanes = 1});

  final GitCommit commit;
  final AuraPalette palette;
  final GraphRow? graph;
  final int maxLanes;

  @override
  Widget build(BuildContext context) {
    final sha = commit.sha.length >= 7 ? commit.sha.substring(0, 7) : commit.sha;
    final date = commit.date.length >= 10 ? commit.date.substring(0, 10) : commit.date;
    final refs = parseGraphRefs(commit.refs);
    final text = Column(
      mainAxisAlignment: MainAxisAlignment.center,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            for (final ref in refs) GitRefChip(ref: ref),
            Expanded(
              child: Text(
                commit.subject,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(color: palette.textPrimary, fontSize: 13),
              ),
            ),
          ],
        ),
        Text(
          '$sha · ${commit.author} · $date',
          overflow: TextOverflow.ellipsis,
          style: TextStyle(color: palette.textDisabled, fontSize: 11),
        ),
      ],
    );
    final graph = this.graph;
    if (graph == null) {
      return Padding(
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.xs),
        child: text,
      );
    }
    return SizedBox(
      height: kGitGraphRowHeight,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
        child: Row(
          children: [
            GitGraphGutter(row: graph, maxLanes: maxLanes),
            const SizedBox(width: AuraSpacing.sm),
            Expanded(child: text),
          ],
        ),
      ),
    );
  }
}

class _Section extends StatelessWidget {
  const _Section({required this.title, required this.palette, required this.children, this.trailing});

  final String title;
  final AuraPalette palette;
  final List<Widget> children;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.sm, 0),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  title.toUpperCase(),
                  style: TextStyle(color: palette.textSecondary, fontSize: 11, fontWeight: FontWeight.w600),
                ),
              ),
              ?trailing,
            ],
          ),
        ),
        ...children,
      ],
    );
  }
}

class _FileRow extends StatelessWidget {
  const _FileRow({
    required this.file,
    required this.palette,
    required this.actionIcon,
    required this.actionTooltip,
    required this.onAction,
    required this.onTap,
  });

  final GitFileChange file;
  final AuraPalette palette;
  final IconData actionIcon;
  final String actionTooltip;
  final VoidCallback? onAction;
  final VoidCallback onTap;

  Color _statusColor() {
    final status = file.staged ? file.indexStatus : file.worktreeStatus;
    return switch (status) {
      'A' => palette.success,
      'D' => palette.danger,
      'R' => palette.brand,
      '?' => palette.textSecondary,
      _ => palette.warning,
    };
  }

  @override
  Widget build(BuildContext context) {
    final status = file.staged ? file.indexStatus : file.worktreeStatus;
    return InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.xs),
        child: Row(
          children: [
            SizedBox(
              width: 16,
              child: Text(status, style: TextStyle(color: _statusColor(), fontWeight: FontWeight.w700, fontSize: 12)),
            ),
            const SizedBox(width: AuraSpacing.xs),
            Expanded(
              child: Text(
                file.path,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(color: palette.textPrimary, fontSize: 13),
              ),
            ),
            IconButton(
              icon: Icon(actionIcon, size: 16),
              tooltip: actionTooltip,
              onPressed: onAction,
              constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
              padding: EdgeInsets.zero,
            ),
          ],
        ),
      ),
    );
  }
}

class _Centered extends StatelessWidget {
  const _Centered({required this.text, required this.palette, this.onRetry});

  final String text;
  final AuraPalette palette;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    return Container(
      color: palette.background,
      child: Center(
        // Scrolls: below Agent tasks this can get half the panel, and a git error can be long.
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(AuraSpacing.lg),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(text, textAlign: TextAlign.center, style: TextStyle(color: palette.textSecondary)),
              if (onRetry != null) ...[
                const SizedBox(height: AuraSpacing.sm),
                TextButton(onPressed: onRetry, child: Text(context.l10n.retry)),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
