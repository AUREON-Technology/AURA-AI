import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/generated_file.dart';
import '../data/generated_files_repository.dart';
import 'generated_file_actions.dart';
import 'generated_file_card.dart' show GeneratedFileTile;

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

/// My files (Library): every file AURA made for the person, newest first, with how much of their
/// storage it uses and what they made this month.
class MyFilesPage extends ConsumerStatefulWidget {
  const MyFilesPage({super.key, this.embedded = false});

  static const path = '/files';

  /// True inside Library's tab, whose own app bar names the page.
  final bool embedded;

  @override
  ConsumerState<MyFilesPage> createState() => _MyFilesPageState();
}

class _MyFilesPageState extends ConsumerState<MyFilesPage> {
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
    return Scaffold(
      backgroundColor: palette.background,
      appBar: widget.embedded
          ? null
          : AppBar(
              backgroundColor: Colors.transparent,
              elevation: 0,
              title: Text(l10n.myFilesTitle, style: Theme.of(context).textTheme.headlineMedium),
            ),
      body: RefreshIndicator(
        onRefresh: _reload,
        child: ListView(
          key: const ValueKey('my-files-list'),
          padding: const EdgeInsets.all(AuraSpacing.lg),
          children: [
            if (_usage != null) ...[_UsageHeader(usage: _usage!), const SizedBox(height: AuraSpacing.md)],
            _FilterChips(selected: _filter, onSelected: _choose),
            const SizedBox(height: AuraSpacing.md),
            if (files.isEmpty && _loading)
              const Padding(
                padding: EdgeInsets.all(AuraSpacing.xl),
                child: Center(child: CircularProgressIndicator()),
              )
            else if (files.isEmpty && _failed)
              AuraEmptyState(
                key: const ValueKey('my-files-error'),
                icon: Icons.cloud_off_outlined,
                title: l10n.myFilesLoadFailed,
                actionLabel: l10n.myFilesRetry,
                onAction: _reload,
                tone: AuraStateTone.error,
              )
            else if (files.isEmpty && _cursor == null)
              AuraEmptyState(
                key: const ValueKey('my-files-empty'),
                icon: Icons.folder_open_outlined,
                title: _filter == MyFilesFilter.all ? l10n.myFilesEmptyTitle : l10n.myFilesEmptyFiltered,
                message: _filter == MyFilesFilter.all ? l10n.myFilesEmptyMessage : null,
              )
            else ...[
              for (final f in files) _FileRow(file: f),
              if (_failed && files.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.sm),
                  child: Text(l10n.myFilesLoadFailed, style: TextStyle(color: palette.danger)),
                ),
              if (_cursor != null)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.md),
                  child: Center(
                    child: AuraButton(
                      key: const ValueKey('my-files-load-more'),
                      label: l10n.myFilesLoadMore,
                      variant: AuraButtonVariant.secondary,
                      loading: _loading,
                      onPressed: _loading ? null : () => _loadPage(_generation),
                    ),
                  ),
                ),
            ],
          ],
        ),
      ),
    );
  }
}

class _UsageHeader extends StatelessWidget {
  const _UsageHeader({required this.usage});

  final GeneratedFilesUsage usage;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final used = formatFileBytes(usage.usedBytes);
    final nearlyFull = usage.usedFraction >= 0.9;
    return AuraCard(
      key: const ValueKey('my-files-usage'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            usage.allowedBytes > 0
                ? l10n.myFilesStorage(used, formatFileBytes(usage.allowedBytes))
                : l10n.myFilesStorageUsed(used),
            style: TextStyle(fontWeight: FontWeight.w600, color: palette.textPrimary),
          ),
          if (usage.allowedBytes > 0) ...[
            const SizedBox(height: AuraSpacing.sm),
            ClipRRect(
              borderRadius: BorderRadius.circular(AuraRadius.pill),
              child: LinearProgressIndicator(
                key: const ValueKey('my-files-storage-bar'),
                value: usage.usedFraction,
                minHeight: 6,
                backgroundColor: palette.surfaceVariant,
                color: nearlyFull ? palette.warning : palette.brand,
              ),
            ),
          ],
          const SizedBox(height: AuraSpacing.sm),
          Text(
            l10n.myFilesMonth(usage.monthFiles.used, usage.monthImages.used, usage.monthVideos.used),
            style: TextStyle(fontSize: 13, color: palette.textSecondary),
          ),
          if (usage.retentionDays != null) ...[
            const SizedBox(height: AuraSpacing.xs),
            Text(
              l10n.myFilesRetention(usage.retentionDays!),
              key: const ValueKey('my-files-retention'),
              style: TextStyle(fontSize: 13, color: palette.textSecondary),
            ),
          ],
        ],
      ),
    );
  }
}

class _FilterChips extends StatelessWidget {
  const _FilterChips({required this.selected, required this.onSelected});

  final MyFilesFilter selected;
  final ValueChanged<MyFilesFilter> onSelected;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    String label(MyFilesFilter f) => switch (f) {
          MyFilesFilter.all => l10n.myFilesFilterAll,
          MyFilesFilter.images => l10n.myFilesFilterImages,
          MyFilesFilter.videos => l10n.myFilesFilterVideos,
          MyFilesFilter.documents => l10n.myFilesFilterDocuments,
          MyFilesFilter.sheets => l10n.myFilesFilterSheets,
        };
    return Wrap(
      spacing: AuraSpacing.sm,
      runSpacing: AuraSpacing.xs,
      children: [
        for (final f in MyFilesFilter.values)
          ChoiceChip(
            key: ValueKey('my-files-filter-${f.name}'),
            label: Text(label(f)),
            selected: f == selected,
            materialTapTargetSize: MaterialTapTargetSize.padded,
            onSelected: (_) => onSelected(f),
          ),
      ],
    );
  }
}

class _FileRow extends ConsumerWidget {
  const _FileRow({required this.file});

  final GeneratedFile file;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final locale = Localizations.maybeLocaleOf(context)?.toLanguageTag();
    final date = file.createdAt == null ? null : DateFormat.yMMMd(locale).format(file.createdAt!.toLocal());
    final meta = [if (file.sizeBytes > 0) formatFileBytes(file.sizeBytes), ?date].join(' · ');
    return InkWell(
      key: ValueKey('my-files-row-${file.id}'),
      borderRadius: BorderRadius.circular(AuraRadius.md),
      onTap: () => openGeneratedFile(context, ref, file),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
        child: Row(
          children: [
            GeneratedFileTile(file: file),
            const SizedBox(width: AuraSpacing.md),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    file.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontWeight: FontWeight.w600, color: palette.textPrimary),
                  ),
                  if (meta.isNotEmpty)
                    Text(meta, style: TextStyle(fontSize: 12, color: palette.textSecondary)),
                ],
              ),
            ),
            PopupMenuButton<String>(
              key: ValueKey('my-files-row-menu-${file.id}'),
              tooltip: l10n.myFilesRowActions(file.name),
              icon: const Icon(Icons.more_vert),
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
      ),
    );
  }
}
