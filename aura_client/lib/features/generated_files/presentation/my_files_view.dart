import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/generated_file.dart';
import '../data/generated_files_repository.dart';
import 'generated_file_actions.dart';
import 'generated_file_card.dart' show GeneratedFilePicture;

/// The kinds each filter chip shows. Documents takes Markdown text too; Images takes charts.
enum MyFilesFilter {
  all({}),
  images({'image', 'chart'}),
  videos({'video'}),
  documents({'document', 'text'}),
  sheets({'sheet'});

  const MyFilesFilter(this.kinds);

  final Set<String> kinds;

  /// The one kind the server can filter on, or null when the filter spans several (those are
  /// narrowed here, page by page).
  String? get serverKind => kinds.length == 1 ? kinds.first : null;

  bool accepts(GeneratedFile file) => kinds.isEmpty || kinds.contains(file.kind);
}

/// Every file AURA made for the person, newest first, over how much of their storage they use:
/// Library's first half.
class MyFilesView extends ConsumerStatefulWidget {
  const MyFilesView({super.key});

  @override
  ConsumerState<MyFilesView> createState() => _MyFilesViewState();
}

class _MyFilesViewState extends ConsumerState<MyFilesView> {
  /// How many pages in a row a filter spanning several kinds may read while they hold none of its
  /// files, before it waits for Load more.
  static const _maxEmptyPages = 3;

  MyFilesFilter _filter = MyFilesFilter.all;
  final List<GeneratedFile> _files = [];
  GeneratedFilesUsage? _usage;
  String? _cursor;
  bool _loading = false;
  bool _failed = false;
  int _generation = 0;

  @override
  void initState() {
    super.initState();
    Future.microtask(_reload);
  }

  Future<void> _reload() async {
    final generation = ++_generation;
    setState(() {
      _files.clear();
      _cursor = null;
      _failed = false;
    });
    await _loadPage(generation);
  }

  Future<void> _loadPage(int generation) async {
    setState(() => _loading = true);
    try {
      var cursor = _cursor;
      for (var empty = 0;; empty++) {
        final page = await ref
            .read(generatedFilesRepositoryProvider)
            .list(kind: _filter.serverKind, before: cursor);
        if (!mounted || generation != _generation) return;
        final kept = page.files.where(_filter.accepts).toList();
        setState(() {
          _files.addAll(kept);
          _usage = page.usage;
          _cursor = page.nextCursor;
        });
        cursor = page.nextCursor;
        if (kept.isNotEmpty || cursor == null || empty + 1 >= _maxEmptyPages) break;
      }
    } catch (_) {
      if (mounted && generation == _generation) setState(() => _failed = true);
    } finally {
      if (mounted && generation == _generation) setState(() => _loading = false);
    }
  }

  void _choose(MyFilesFilter filter) {
    if (filter == _filter) return;
    _filter = filter;
    _reload();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final gone = ref.watch(goneGeneratedFilesProvider);
    final files = [for (final f in _files) if (!gone.contains(f.id)) f];
    return RefreshIndicator(
      onRefresh: _reload,
      child: CustomScrollView(
        key: const ValueKey('my-files-list'),
        physics: const AlwaysScrollableScrollPhysics(),
        slivers: [
          SliverPadding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg),
            sliver: SliverToBoxAdapter(
              child: _Head(usage: _usage, filter: _filter, onFilter: _choose),
            ),
          ),
          if (files.isEmpty)
            SliverToBoxAdapter(child: _nothing(l10n))
          else
            SliverPadding(
              padding: const EdgeInsets.all(AuraSpacing.lg),
              sliver: SliverGrid.builder(
                gridDelegate: SliverGridDelegateWithMaxCrossAxisExtent(
                  maxCrossAxisExtent: 220,
                  mainAxisSpacing: AuraSpacing.lg,
                  crossAxisSpacing: AuraSpacing.lg,
                  // The picture, then the name and the date at the person's text size.
                  mainAxisExtent: 132 + MediaQuery.textScalerOf(context).scale(44),
                ),
                itemCount: files.length,
                itemBuilder: (_, index) => _FileCell(key: ValueKey(files[index].id), file: files[index]),
              ),
            ),
          if (files.isNotEmpty)
            SliverPadding(
              padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
              sliver: SliverToBoxAdapter(
                child: Column(
                  children: [
                    if (_failed) Text(l10n.myFilesLoadFailed, style: TextStyle(color: palette.danger)),
                    if (_cursor != null)
                      Padding(
                        padding: const EdgeInsets.only(top: AuraSpacing.sm),
                        child: AuraButton(
                          key: const ValueKey('my-files-load-more'),
                          label: l10n.myFilesLoadMore,
                          variant: AuraButtonVariant.secondary,
                          loading: _loading,
                          onPressed: _loading ? null : () => _loadPage(_generation),
                        ),
                      ),
                  ],
                ),
              ),
            ),
        ],
      ),
    );
  }

  /// What shows in place of the files: they are loading, could not load, or there are none.
  Widget _nothing(AppLocalizations l10n) {
    if (_loading) {
      return const Padding(
        padding: EdgeInsets.all(AuraSpacing.xl),
        child: Center(child: CircularProgressIndicator()),
      );
    }
    if (_failed) {
      return AuraEmptyState(
        key: const ValueKey('my-files-error'),
        icon: Icons.cloud_off_outlined,
        title: l10n.myFilesLoadFailed,
        actionLabel: l10n.myFilesRetry,
        onAction: _reload,
        tone: AuraStateTone.error,
      );
    }
    final all = _filter == MyFilesFilter.all;
    // Older pages may still hold some of the kind asked for.
    final more = _cursor != null;
    return AuraEmptyState(
      key: const ValueKey('my-files-empty'),
      icon: Icons.folder_open_outlined,
      title: all ? l10n.myFilesEmptyTitle : l10n.myFilesEmptyFiltered,
      message: all ? l10n.myFilesEmptyMessage : null,
      actionLabel: more ? l10n.myFilesLoadMore : null,
      onAction: more ? () => _loadPage(_generation) : null,
    );
  }
}

/// What the page holds and how full the person's storage is, with the choice of one kind of file.
class _Head extends StatelessWidget {
  const _Head({required this.usage, required this.filter, required this.onFilter});

  final GeneratedFilesUsage? usage;
  final MyFilesFilter filter;
  final ValueChanged<MyFilesFilter> onFilter;

  String _label(AppLocalizations l10n, MyFilesFilter f) => switch (f) {
        MyFilesFilter.all => l10n.myFilesFilterAll,
        MyFilesFilter.images => l10n.myFilesFilterImages,
        MyFilesFilter.videos => l10n.myFilesFilterVideos,
        MyFilesFilter.documents => l10n.myFilesFilterDocuments,
        MyFilesFilter.sheets => l10n.myFilesFilterSheets,
      };

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final style = Theme.of(context).textTheme.bodySmall;
    final usage = this.usage;
    // In a right to left sentence a size would come out as "MB 18".
    String size(int bytes) => Directionality.of(context) == TextDirection.rtl
        ? '\u2066${formatFileBytes(bytes)}\u2069'
        : formatFileBytes(bytes);
    return Row(
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(l10n.myFilesLead, style: style),
              if (usage != null)
                Text(
                  usage.allowedBytes > 0
                      ? l10n.myFilesStorage(size(usage.usedBytes), size(usage.allowedBytes))
                      : l10n.myFilesStorageUsed(size(usage.usedBytes)),
                  key: const ValueKey('my-files-usage'),
                  // Nearly full is said in the warning colour, and in words by the figure itself.
                  style: style?.copyWith(color: usage.usedFraction >= 0.9 ? palette.warning : null),
                ),
              if (usage?.retentionDays != null)
                Text(
                  l10n.myFilesRetention(usage!.retentionDays!),
                  key: const ValueKey('my-files-retention'),
                  style: style,
                ),
            ],
          ),
        ),
        PopupMenuButton<MyFilesFilter>(
          key: const ValueKey('my-files-filter'),
          tooltip: l10n.myFilesFilterTooltip(_label(l10n, filter)),
          initialValue: filter,
          icon: Icon(
            Icons.filter_list,
            color: filter == MyFilesFilter.all ? palette.textSecondary : palette.brandOnSurfaceText,
          ),
          onSelected: onFilter,
          itemBuilder: (_) => [
            for (final f in MyFilesFilter.values)
              PopupMenuItem(key: ValueKey('my-files-filter-${f.name}'), value: f, child: Text(_label(l10n, f))),
          ],
        ),
      ],
    );
  }
}

class _FileCell extends ConsumerWidget {
  const _FileCell({super.key, required this.file});

  final GeneratedFile file;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final locale = Localizations.maybeLocaleOf(context)?.toLanguageTag();
    final date = file.createdAt == null ? null : DateFormat.yMMMd(locale).format(file.createdAt!.toLocal());
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Expanded(
          child: Material(
            color: palette.surface,
            borderRadius: BorderRadius.circular(AuraRadius.lg),
            clipBehavior: Clip.antiAlias,
            child: InkWell(
              key: ValueKey('my-files-row-${file.id}'),
              onTap: () => openGeneratedFile(context, ref, file),
              child: GeneratedFilePicture(file: file),
            ),
          ),
        ),
        Row(
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    file.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
                  if (date != null) Text(date, maxLines: 1, style: Theme.of(context).textTheme.bodySmall),
                ],
              ),
            ),
            PopupMenuButton<String>(
              key: ValueKey('my-files-row-menu-${file.id}'),
              tooltip: l10n.myFilesRowActions(file.name),
              icon: const Icon(Icons.more_vert, size: 20),
              onSelected: (choice) {
                switch (choice) {
                  case 'open':
                    openGeneratedFile(context, ref, file);
                  case 'download':
                    downloadGeneratedFile(context, ref, file);
                  case 'delete':
                    deleteGeneratedFile(context, ref, file);
                }
              },
              itemBuilder: (_) => [
                PopupMenuItem(value: 'open', child: Text(l10n.generatedFileOpen)),
                PopupMenuItem(value: 'download', child: Text(l10n.generatedFileDownload)),
                PopupMenuItem(value: 'delete', child: Text(l10n.generatedFileDelete)),
              ],
            ),
          ],
        ),
      ],
    );
  }
}
