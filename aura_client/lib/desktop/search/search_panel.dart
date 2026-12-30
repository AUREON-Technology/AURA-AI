/// Search in files (Ctrl/Cmd+Shift+F): the lines of the open folder's files that hold a text.
///
/// The daemon looks (`GET /search`): it runs no program, never leaves the folder, skips generated
/// folders and shows no line of a file of passwords or keys. Nothing is looked for while typing, only
/// on Enter, so a large folder is read once per question.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client.dart' show HostdControlError;
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/host/host_access.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/l10n/l10n.dart';

/// One line that holds the text. [path] is relative to the folder, with `/`.
typedef SearchMatch = ({String path, int line, String text});

/// The last search and what it found. Kept while the IDE is open, so leaving the panel for a file and
/// coming back does not lose it.
class FileSearchState {
  const FileSearchState({
    this.root,
    this.query = '',
    this.matchCase = false,
    this.running = false,
    this.matches,
    this.more = false,
    this.error,
  });

  /// The folder that was searched. Results of another folder are not this one's.
  final String? root;
  final String query;
  final bool matchCase;
  final bool running;

  /// Null before the first answer.
  final List<SearchMatch>? matches;

  /// There was more than [matches], or the daemon stopped looking.
  final bool more;
  final String? error;

  /// [matches] by file, in the order found.
  Map<String, List<SearchMatch>> get byFile {
    final files = <String, List<SearchMatch>>{};
    for (final match in matches ?? const <SearchMatch>[]) {
      files.putIfAbsent(match.path, () => []).add(match);
    }
    return files;
  }
}

class FileSearchNotifier extends Notifier<FileSearchState> {
  int _latest = 0;

  @override
  FileSearchState build() => const FileSearchState();

  Future<void> search(String root, String query, {required bool matchCase}) async {
    final asked = ++_latest;
    if (query.trim().isEmpty) {
      state = FileSearchState(matchCase: matchCase);
      return;
    }
    state = FileSearchState(root: root, query: query, matchCase: matchCase, running: true);
    FileSearchState answer;
    try {
      final found = await ref.read(hostdControlClientProvider).searchFiles(root: root, text: query, matchCase: matchCase);
      answer = FileSearchState(
        root: root,
        query: query,
        matchCase: matchCase,
        more: found['more'] == true,
        matches: [
          for (final m in (found['matches'] as List? ?? const []).whereType<Map<String, dynamic>>())
            (path: '${m['path']}', line: (m['line'] as num?)?.toInt() ?? 1, text: '${m['text']}'),
        ],
      );
    } catch (error) {
      // A daemon from before this panel has no such route.
      final old = error is HostdControlError && error.statusCode == 404 && error.code != 'root_not_granted';
      answer = FileSearchState(
        root: root,
        query: query,
        matchCase: matchCase,
        error: old ? currentL10n.ideSearchOldDaemon : '$error',
      );
    }
    // A newer search was asked for in the meantime: its answer is the one to show.
    if (ref.mounted && asked == _latest) state = answer;
  }
}

final fileSearchProvider = NotifierProvider<FileSearchNotifier, FileSearchState>(FileSearchNotifier.new);

class SearchPanel extends ConsumerStatefulWidget {
  const SearchPanel({super.key});

  @override
  ConsumerState<SearchPanel> createState() => _SearchPanelState();
}

class _SearchPanelState extends ConsumerState<SearchPanel> {
  late final TextEditingController _text;
  final _focus = FocusNode();

  @override
  void initState() {
    super.initState();
    _text = TextEditingController(text: ref.read(fileSearchProvider).query);
    _focusField();
  }

  /// The panel was asked for: the field is ready to type in, with the last text selected.
  void _focusField() => WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        _focus.requestFocus();
        _text.selection = TextSelection(baseOffset: 0, extentOffset: _text.text.length);
      });

  @override
  void dispose() {
    _text.dispose();
    _focus.dispose();
    super.dispose();
  }

  void _search(String root, {bool? matchCase}) => ref
      .read(fileSearchProvider.notifier)
      .search(root, _text.text, matchCase: matchCase ?? ref.read(fileSearchProvider).matchCase);

  /// Opens the file and shows the line. The short wait is for a file that was not open yet, as in the
  /// Problems panel.
  Future<void> _open(SearchMatch match, String workspaceId) async {
    final bus = ref.read(ideEventBusProvider);
    await ref
        .read(editorNotifierProvider.notifier)
        .openTab(tabId: match.path, path: match.path, workspaceId: workspaceId);
    await Future<void>.delayed(const Duration(milliseconds: 300));
    if (mounted) bus.publish(RevealPositionRequested(match.path, match.line, 1));
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final workspaces = ref.watch(workspaceNotifierProvider);
    final folder = workspaces.activeWorkspace;
    ref.listen(layoutNotifierProvider.select((s) => s.searchFocusRequests), (_, _) => _focusField());

    // What can be searched: the open folder, once it is shared. The daemon refuses any other.
    final root = workspaces.hostdRoots.any((r) => r.path == folder?.rootPath) ? folder?.rootPath : null;

    final Widget body;
    if (folder == null) {
      body = _Note(l10n.ideCmdNoWorkspace);
    } else if (root == null) {
      body = HostAccessNotice(
        workspaceRoot: folder.rootPath,
        grantMessage: l10n.ideSearchGrant,
        background: palette.background,
      );
    } else {
      body = _results(folder.id, root);
    }

    return Material(
      color: palette.panel,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.md, AuraSpacing.xs),
            child: Semantics(
              header: true,
              child: Text(
                l10n.ideSearchTitle,
                style: Theme.of(context).textTheme.labelMedium?.copyWith(
                      fontWeight: FontWeight.w600,
                      color: palette.textSecondary,
                    ),
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm),
            child: Row(
              children: [
                Expanded(
                  child: TextField(
                    key: const ValueKey('ide-search-field'),
                    controller: _text,
                    focusNode: _focus,
                    enabled: root != null,
                    style: const TextStyle(fontSize: 13),
                    // Part of one line, as the daemon takes it.
                    inputFormatters: [FilteringTextInputFormatter.singleLineFormatter, LengthLimitingTextInputFormatter(1000)],
                    decoration: InputDecoration(isDense: true, hintText: l10n.ideSearchHint),
                    textInputAction: TextInputAction.search,
                    onSubmitted: root == null
                        ? null
                        : (_) {
                            _search(root);
                            _focus.requestFocus();
                          },
                  ),
                ),
                IconButton(
                  key: const ValueKey('ide-search-case'),
                  tooltip: l10n.ideSearchMatchCase,
                  isSelected: ref.watch(fileSearchProvider.select((s) => s.matchCase)),
                  visualDensity: VisualDensity.compact,
                  // "Aa", as other editors mark it; the font has no icon for it.
                  icon: Text('Aa', style: TextStyle(fontSize: 13, color: palette.textSecondary)),
                  selectedIcon: Text(
                    'Aa',
                    style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: palette.brandOnSurfaceText),
                  ),
                  onPressed: root == null
                      ? null
                      : () => _search(root, matchCase: !ref.read(fileSearchProvider).matchCase),
                ),
              ],
            ),
          ),
          Expanded(child: body),
        ],
      ),
    );
  }

  Widget _results(String workspaceId, String root) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final search = ref.watch(fileSearchProvider);
    // Before a search, and after a switch to another folder, there is nothing of this one's to show.
    if (search.root != root) return _Note(l10n.ideSearchSecretsNote);
    if (search.running) return const Center(child: CircularProgressIndicator());
    if (search.error != null) return _Note(search.error!, color: palette.danger);
    final files = search.byFile;
    if (files.isEmpty) return _Note(search.more ? l10n.ideSearchStopped : l10n.ideSearchNone);

    final small = TextStyle(fontSize: 11, color: palette.textSecondary);
    // One flat list, so a long answer builds only the rows on screen.
    final rows = <Object>[
      for (final MapEntry(:key, :value) in files.entries) ...[key, ...value],
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.xs),
          child: Semantics(
            liveRegion: true,
            child: Text(
              [
                l10n.ideSearchFound(l10n.ideSearchResults(search.matches!.length), l10n.ideSearchFiles(files.length)),
                if (search.more) l10n.ideSearchMore,
              ].join(' '),
              key: const ValueKey('ide-search-summary'),
              style: small,
            ),
          ),
        ),
        Expanded(
          child: ListView.builder(
            itemCount: rows.length,
            itemBuilder: (context, i) => switch (rows[i]) {
              final String path => Padding(
                  padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.md, 2),
                  child: Text(
                    path,
                    // A path reads left to right in an Arabic panel too.
                    textDirection: TextDirection.ltr,
                    style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: palette.textPrimary),
                  ),
                ),
              final Object row => _MatchRow(
                  match: row as SearchMatch,
                  query: search.query,
                  matchCase: search.matchCase,
                  onOpen: () => _open(row, workspaceId),
                ),
            },
          ),
        ),
      ],
    );
  }
}

/// A line with the text it was found for in bold.
class _MatchRow extends StatelessWidget {
  const _MatchRow({required this.match, required this.query, required this.matchCase, required this.onOpen});

  final SearchMatch match;
  final String query;
  final bool matchCase;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final text = match.text;
    final at = matchCase ? text.indexOf(query) : text.toLowerCase().indexOf(query.toLowerCase());
    // Lower-casing can change a text's length (a few letters do), and a cut line may not hold it.
    final found = at >= 0 && at + query.length <= text.length;
    return InkWell(
      onTap: onOpen,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: 3),
        child: Row(
          textDirection: TextDirection.ltr,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(
              width: 36,
              child: Text(
                '${match.line}',
                textDirection: TextDirection.ltr,
                style: TextStyle(fontSize: 11, color: palette.textSecondary),
              ),
            ),
            Expanded(
              child: Text.rich(
                TextSpan(
                  children: found
                      ? [
                          TextSpan(text: text.substring(0, at)),
                          TextSpan(
                            text: text.substring(at, at + query.length),
                            style: TextStyle(fontWeight: FontWeight.w700, color: palette.textPrimary),
                          ),
                          TextSpan(text: text.substring(at + query.length)),
                        ]
                      : [TextSpan(text: text)],
                ),
                textDirection: TextDirection.ltr,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: AuraTypography.code(palette, fontSize: 12, color: palette.textSecondary),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Note extends StatelessWidget {
  const _Note(this.text, {this.color});

  final String text;
  final Color? color;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.all(AuraSpacing.md),
        child: Text(
          text,
          style: Theme.of(context).textTheme.bodySmall?.copyWith(color: color ?? AuraPalette.of(context).textSecondary),
        ),
      );
}
