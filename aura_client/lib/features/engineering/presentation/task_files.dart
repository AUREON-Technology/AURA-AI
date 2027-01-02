/// Files added to a build before it is sent (ADR-064): each is uploaded as it is picked, and the
/// build names the uploaded ids. Used by Code's box with "Show me the plan first" on and by the
/// desktop app's New build page.
library;

import 'dart:async';
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/files/file_words.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/agent_task_repository.dart';

/// Picks files to attach; `(name, bytes)` each. A provider so tests can stand in for the picker.
final projectFilePickerProvider = Provider<Future<List<(String, Uint8List)>> Function()>(
  (ref) => () async {
    final picked = await FilePicker.platform.pickFiles(allowMultiple: true, withData: true);
    return [
      for (final file in picked?.files ?? const <PlatformFile>[])
        if (file.bytes != null) (file.name, file.bytes!),
    ];
  },
);

class TaskFile {
  TaskFile(this.name, this.bytes);

  final String name;
  final Uint8List bytes;
  TaskAttachment? uploaded;
  bool failed = false;

  /// Why it failed, in the person's words (too large, or the server's own reason); null when the
  /// cause is not known more precisely than "failed".
  String? error;

  /// Not ready to be named in a build yet: on its way, or still being read by the server.
  bool get uploading => !failed && (uploaded == null || reading);

  bool get reading => uploaded?.state == 'reading';
}

/// The picked files and their uploads. Tells its listeners at every step.
class TaskFiles extends ChangeNotifier {
  final List<TaskFile> files = [];
  bool _disposed = false;

  /// How long between looks at a file the server is still reading.
  @visibleForTesting
  static Duration pollEvery = const Duration(seconds: 4);

  bool get uploading => files.any((f) => f.uploading);

  /// The ids a build names: the files that arrived.
  List<String> get ids => [for (final f in files) ?f.uploaded?.id];

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }

  void _changed() {
    if (!_disposed) notifyListeners();
  }

  void clear() {
    files.clear();
    _changed();
  }

  void remove(TaskFile file) {
    files.remove(file);
    _changed();
  }

  Future<void> pick(WidgetRef ref, AppLocalizations l10n) async {
    await add(ref, l10n, await ref.read(projectFilePickerProvider)());
  }

  /// Follows a file the server is still reading until it is done or taken off the list.
  Future<void> _follow(Future<TaskAttachment> Function(String id) look, TaskFile file) async {
    while (file.reading) {
      await Future<void>.delayed(pollEvery);
      if (_disposed || !files.contains(file)) return;
      try {
        file.uploaded = await look(file.uploaded!.id);
        _changed();
      } catch (_) {
        // Offline for a moment: looked at again.
      }
    }
  }

  Future<void> add(WidgetRef ref, AppLocalizations l10n, List<(String, Uint8List)> picked) async {
    for (final (name, bytes) in picked) {
      if (_disposed) return;
      final file = TaskFile(name, bytes);
      files.add(file);
      await upload(ref, l10n, file);
    }
  }

  Future<void> upload(WidgetRef ref, AppLocalizations l10n, TaskFile file) async {
    file
      ..failed = false
      ..error = null;
    _changed();
    final send = ref.read(taskAttachmentUploaderProvider);
    final look = ref.read(taskAttachmentReaderProvider);
    // Said before sending: a file over the limit would be refused by the gateway (or by nginx before
    // it) after the whole upload, with nothing the person could act on.
    final limit = await ref.read(taskAttachmentLimitProvider.future);
    if (limit != null && file.bytes.length > limit) return _fail(file, l10n.attachTooLarge(_megabytes(limit)));
    try {
      file.uploaded = await send(file.name, file.bytes);
      _changed();
      unawaited(_follow(look, file));
    } catch (error) {
      // 413 is nginx's answer to a body over its cap; a 422 with `limit_bytes` is the gateway's.
      final reported = error is AuraApiError ? error.details['limit_bytes'] : null;
      final tooLarge = error is AuraApiError && (error.statusCode == 413 || reported is num);
      final bound = reported is num ? reported.toInt() : limit;
      _fail(
        file,
        tooLarge && bound != null ? l10n.attachTooLarge(_megabytes(bound)) : AuraFailure.from(error).message,
      );
    }
  }

  void _fail(TaskFile file, String message) {
    file
      ..failed = true
      ..error = message;
    _changed();
  }

  /// `25000000` -> `25 MB`, `1500000` -> `1.5 MB` (decimal megabytes, as the limit is set in bytes).
  static String _megabytes(int bytes) {
    final mb = bytes / 1000000;
    return '${mb == mb.roundToDouble() ? mb.toInt() : mb.toStringAsFixed(1)} MB';
  }
}

class TaskFileRow extends StatelessWidget {
  const TaskFileRow({super.key, required this.file, required this.onRemove, required this.onRetry});

  final TaskFile file;
  final VoidCallback onRemove;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final status = file.uploaded?.status;
    final details = file.uploaded?.details;
    final known = details != null && details.isKnown;
    final byName = known && details.family == 'archive' ? details.files - details.filesRead : 0;
    final (icon, color, word) = file.failed
        ? (Icons.error_outline, palette.danger, l10n.attachStatusFailed)
        : file.uploading
            ? (
                Icons.upload_outlined,
                palette.textSecondary,
                // Arrived, and the server is still at it: how far it has got.
                known ? fileReadState(l10n, '', details, state: 'reading').text : l10n.attachStatusUploading,
              )
            : switch (status) {
                'read' => (Icons.check_circle_outline, palette.success, l10n.attachStatusRead),
                'partly_read' => (
                    Icons.rule,
                    palette.warning,
                    byName > 0 ? l10n.attachPartlyByName(byName) : l10n.attachStatusPartly,
                  ),
                _ when known => (
                    Icons.visibility_off_outlined,
                    palette.warning,
                    fileReadState(l10n, 'unreadable', details, state: file.uploaded!.state).text,
                  ),
                _ => (Icons.visibility_off_outlined, palette.warning, l10n.attachStatusUnreadable),
              };
    return Padding(
      key: ValueKey('new-project-file-${file.name}'),
      padding: const EdgeInsets.only(bottom: AuraSpacing.xs),
      child: Semantics(
        label: '${file.name}: $word${file.error == null ? '' : '. ${file.error}'}',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, size: 18, color: color),
                const SizedBox(width: AuraSpacing.xs),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(file.name, overflow: TextOverflow.ellipsis),
                      if (known)
                        Text(fileTypeLine(l10n, details),
                            style: Theme.of(context).textTheme.labelSmall?.copyWith(color: palette.textSecondary)),
                    ],
                  ),
                ),
                const SizedBox(width: AuraSpacing.sm),
                Flexible(
                  child: Text(word,
                      key: ValueKey('new-project-file-${file.name}-status'),
                      textAlign: TextAlign.end,
                      style: Theme.of(context).textTheme.labelSmall?.copyWith(color: color)),
                ),
                if (file.failed)
                  IconButton(tooltip: l10n.attachRetry, icon: const Icon(Icons.refresh), onPressed: onRetry),
                IconButton(tooltip: l10n.attachRemove, icon: const Icon(Icons.close), onPressed: file.uploading && !file.reading ? null : onRemove),
              ],
            ),
            if (file.error != null)
              Padding(
                padding: const EdgeInsetsDirectional.only(start: 26),
                child: Text(
                  file.error!,
                  key: ValueKey('new-project-file-${file.name}-error'),
                  style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.danger),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
