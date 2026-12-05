/// Code editor view for Desktop IDE.
///
/// Uses the EditorProvider abstraction to support multiple editor implementations.
library;

import 'package:aura_client/core/locale/text_direction.dart';
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/editor/editor_abstraction.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/editor/editor_tab.dart';
import 'package:aura_client/desktop/editor/providers/flutter_code_editor_provider.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/workspace/workspace_file_service.dart';
import 'package:aura_client/l10n/l10n.dart';

class CodeEditorView extends ConsumerWidget {
  const CodeEditorView({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final editorState = ref.watch(editorNotifierProvider);
    final activeTab = editorState.activeTab;

    if (activeTab == null) {
      return const _EmptyEditorPlaceholder();
    }

    // Keying by tab id ensures the editor state (and its async load) resets
    // when the active tab changes, rather than reusing stale State.
    // The workspace and the tab's revision are part of the key: the same relative path in another
    // workspace is a different file, and a reload from disk must rebuild the view around the new
    // text rather than keep showing the old.
    return _EditorContent(
      key: ValueKey('${editorState.workspaceId}|${activeTab.id}|${activeTab.revision}'),
      tab: activeTab,
    );
  }
}

class _EmptyEditorPlaceholder extends StatelessWidget {
  const _EmptyEditorPlaceholder();

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(Icons.code_outlined, size: 64, color: palette.textDisabled),
          const SizedBox(height: AuraSpacing.md),
          Text(
            context.l10n.editorNoFileOpen,
            style: TextStyle(color: palette.textSecondary, fontSize: 18),
          ),
          const SizedBox(height: AuraSpacing.xs),
          Text(
            context.l10n.editorNoFileOpenHint,
            style: TextStyle(color: palette.textDisabled, fontSize: 12),
          ),
        ],
      ),
    );
  }
}

class _EditorContent extends ConsumerStatefulWidget {
  const _EditorContent({super.key, required this.tab});

  final EditorTab tab;

  @override
  ConsumerState<_EditorContent> createState() => _EditorContentState();
}

class _EditorContentState extends ConsumerState<_EditorContent> {
  EditorController? _controller;
  InMemoryEditorDocument? _document;
  String? _loadError;
  /// Hot exit (M8.8): set when this tab's text came back from an unsaved-changes backup.
  String? _restoredNotice;
  bool _restoredOverChange = false;
  bool _loading = true;
  StreamSubscription<IdeEvent>? _ideEventSubscription;
  StreamSubscription<EditorDocument>? _documentChangeSubscription;

  @override
  void initState() {
    super.initState();
    _initializeEditor();
    // D6 Part D: the keybinding in desktop_shortcuts.dart publishes this rather than calling
    // the controller directly, since the shell doesn't hold a reference to whichever editor
    // instance is currently focused -- this widget is the only place that does.
    _ideEventSubscription = ref.read(ideEventBusProvider).stream.listen((event) {
      if (event is RequestInlineCompletionRequested) {
        // This editor stays mounted under Settings, and the bus reaches it there.
        if (_onScreen) {
          _controller?.executeCommand(RequestInlineCompletionCommand(stillWanted: () => _onScreen));
        }
      } else if (event is RevealPositionRequested &&
          ref.read(editorNotifierProvider.notifier).isSameTabPath(event.path, widget.tab.path)) {
        _controller?.executeCommand(RevealPositionCommand(line: event.line, column: event.column));
      }
    });
  }

  /// Whether this file is one the user can see: still mounted, and not covered by Settings.
  bool get _onScreen => mounted && !ref.read(layoutNotifierProvider).showSettings;

  Future<void> _initializeEditor() async {
    final languageId = _getLanguageId(widget.tab.path);
    final notifier = ref.read(editorNotifierProvider.notifier);
    final cached = notifier.contentFor(widget.tab.id);

    String initialText = cached ?? '';
    String? loadError;
    String? restoredNotice;
    var restoredOverChange = false;
    final root = ref.read(workspaceNotifierProvider).activeWorkspace?.rootPath;
    if (cached == null) {
      if (root != null) {
        try {
          initialText = await WorkspaceFileService(root).readFile(widget.tab.path);
          // The tab may have been closed (or the workspace switched) while the file was being
          // read; recording it now would leave a stale buffer for the next tab of this path.
          if (!mounted) return;
          notifier.recordDiskBase(widget.tab.id, initialText);
          notifier.setContent(widget.tab.id, initialText);
        } catch (e) {
          loadError = currentL10n.editorCouldNotRead(widget.tab.path, '$e');
        }
      } else {
        loadError = currentL10n.editorNoActiveWorkspace;
      }
    } else if (notifier.wasRestored(widget.tab.id)) {
      // The text is an unsaved buffer from the last session (hot exit). Say so, and check the
      // file underneath it: if it changed since, saving would overwrite that change.
      restoredNotice = currentL10n.editorRestoredNotice;
      if (root != null) {
        try {
          final onDisk = await WorkspaceFileService(root).readFile(widget.tab.path);
          if (notifier.restoredOverChangedFile(widget.tab.id, onDisk)) {
            restoredOverChange = true;
            restoredNotice = currentL10n.editorRestoredOverChange;
          }
        } catch (_) {
          // Deleted or unreadable since: the restored text is still the user's work.
        }
      }
    }

    if (!mounted) return;
    setState(() {
      _document = InMemoryEditorDocument(
        id: widget.tab.id,
        path: widget.tab.path,
        initialText: initialText,
        languageId: languageId,
      );
      _controller = ref.read(editorProviderProvider).createController(_document!);
      // A programmatic mutation (D6's inline-completion insertion, so far the only caller) sets
      // the underlying text controller directly rather than going through a widget `onChanged`
      // callback, which Flutter only fires for user-driven input -- so without this listener an
      // accepted completion would render but never reach editorNotifierProvider, and a
      // subsequent Save would silently drop it.
      _documentChangeSubscription = _controller!.onDocumentChange.listen((doc) => _handleTextChange(doc.text));
      _loadError = loadError;
      _restoredNotice = restoredNotice;
      _restoredOverChange = restoredOverChange;
      _loading = false;
    });
    // Restore the session-persisted cursor/selection (2026-09-25 audit follow-up: these were
    // saved to desktopEditorState but never applied back on reopen). Clamped to the actual
    // loaded text length, since the file may have changed on disk since the offset was saved.
    // Best-effort: an out-of-range offset from a stale/corrupt save should never crash the
    // editor from opening.
    final restoredSelection = widget.tab.selection;
    final restoredCursor = widget.tab.cursorPosition;
    final maxOffset = initialText.length;
    if (restoredSelection != null) {
      final clamped = EditorSelection(
        start: restoredSelection.start.clamp(0, maxOffset),
        end: restoredSelection.end.clamp(0, maxOffset),
      );
      unawaited(_controller?.setSelection(clamped));
    } else if (restoredCursor != null) {
      unawaited(_controller?.setCursor(EditorCursor(offset: restoredCursor.offset.clamp(0, maxOffset))));
    }
  }

  String _getLanguageId(String path) {
    final ext = path.contains('.') ? path.split('.').last.toLowerCase() : '';
    switch (ext) {
      case 'dart': return 'dart';
      case 'py': return 'python';
      case 'js': return 'javascript';
      case 'ts': return 'typescript';
      case 'json': return 'json';
      case 'yaml':
      case 'yml': return 'yaml';
      case 'md': return 'markdown';
      case 'sh': return 'shell';
      case 'ps1': return 'powershell';
      default: return 'plaintext';
    }
  }

  @override
  void dispose() {
    _ideEventSubscription?.cancel();
    _documentChangeSubscription?.cancel();
    _controller?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_loading || _controller == null || _document == null) {
      return const Center(child: CircularProgressIndicator());
    }

    return LtrContent(child: Container(
      color: AuraPalette.of(context).background,
      child: Column(
        children: [
          if (_restoredNotice != null)
            Semantics(
              liveRegion: true,
              child: Container(
                width: double.infinity,
                color: (_restoredOverChange ? AuraPalette.of(context).warning : AuraPalette.of(context).info)
                    .withValues(alpha: 0.12),
                padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.xs),
                child: Text(
                  _restoredNotice!,
                  style: TextStyle(color: AuraPalette.of(context).textPrimary, fontSize: 12),
                ),
              ),
            ),
          if (_loadError != null)
            Container(
              width: double.infinity,
              color: AuraPalette.of(context).danger.withValues(alpha: 0.1),
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.xs),
              child: Text(
                _loadError!,
                style: TextStyle(color: AuraPalette.of(context).danger, fontSize: 12),
              ),
            ),
          Expanded(
            // A file that failed to load is not shown as an empty, editable buffer: typing into
            // it and saving would replace the file the editor could not read (a non-UTF-8 or
            // locked file) with whatever was typed.
            child: _loadError != null
                ? Center(
                    child: Padding(
                      padding: const EdgeInsets.all(AuraSpacing.lg),
                      child: Text(
                        context.l10n.editorNotEditable,
                        textAlign: TextAlign.center,
                        style: TextStyle(color: AuraPalette.of(context).textSecondary, fontSize: 13),
                      ),
                    ),
                  )
                : FlutterCodeEditorWidget(
                    controller: _controller!,
                    onTextChange: _handleTextChange,
                    onSelectionChange: _handleSelectionChange,
                    onCursorChange: _handleCursorChange,
                  ),
          ),
        ],
      ),
    ));
  }

  void _handleTextChange(String text) {
    ref.read(editorNotifierProvider.notifier).setContent(widget.tab.id, text);
    if (!widget.tab.isDirty) {
      ref.read(editorNotifierProvider.notifier).markDirty(widget.tab.id, true);
    }
  }

  void _handleSelectionChange(EditorSelection selection) {
    ref.read(editorNotifierProvider.notifier).updateSelection(widget.tab.id, selection);
  }

  void _handleCursorChange(EditorCursor cursor) {
    ref.read(editorNotifierProvider.notifier).updateCursor(widget.tab.id, cursor);
  }
}
