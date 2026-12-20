import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/generated_file.dart';
import '../data/generated_files_repository.dart';
import 'generated_file_actions.dart';
import 'generated_file_card.dart' show AiMadeBadge;

/// A made image or chart on its own, on black: pinch to zoom, with Download, Make another (when the
/// chat that made it is known), Report and Delete.
class ImageFullViewPage extends ConsumerWidget {
  const ImageFullViewPage({super.key, required this.file, this.onMakeAnother});

  final GeneratedFile file;

  /// Sends "Make another version of `name`" to the chat that made it. Null where there is no such
  /// chat (My files), and Make another is not offered.
  final ValueChanged<GeneratedFile>? onMakeAnother;

  // A photo viewer's backdrop: black whatever the theme, so the image reads as it is.
  static const _backdrop = Colors.black;
  static const _onBackdrop = Colors.white;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final bytes = ref.watch(generatedFileBytesProvider(file.id));
    final gone = ref.watch(goneGeneratedFilesProvider).contains(file.id) || bytes.error is GeneratedFileGone;
    return Scaffold(
      key: const ValueKey('generated-image-full-view'),
      backgroundColor: _backdrop,
      appBar: AppBar(
        backgroundColor: _backdrop,
        foregroundColor: _onBackdrop,
        title: Text(file.name, maxLines: 1, overflow: TextOverflow.ellipsis),
        actions: [
          if (!gone)
            IconButton(
              key: const ValueKey('generated-image-download'),
              tooltip: l10n.generatedFileDownload,
              icon: const Icon(Icons.download_rounded),
              onPressed: () => downloadGeneratedFile(context, ref, file),
            ),
          if (!gone)
            PopupMenuButton<String>(
              key: const ValueKey('generated-image-more'),
              tooltip: l10n.generatedFileMore,
              icon: const Icon(Icons.more_vert),
              onSelected: (choice) async {
                if (choice == 'report') {
                  await reportGeneratedFile(context, ref, file);
                } else if (choice == 'delete') {
                  final deleted = await deleteGeneratedFile(context, ref, file);
                  if (deleted && context.mounted) Navigator.of(context).maybePop();
                }
              },
              itemBuilder: (_) => [
                PopupMenuItem(
                  value: 'report',
                  key: const ValueKey('generated-image-report'),
                  child: Text(l10n.generatedImageReport),
                ),
                PopupMenuItem(
                  value: 'delete',
                  key: const ValueKey('generated-image-delete'),
                  child: Text(l10n.generatedImageDelete),
                ),
              ],
            ),
        ],
      ),
      body: SafeArea(
        child: Column(
          children: [
            Expanded(
              child: gone
                  ? Center(
                      child: Padding(
                        padding: const EdgeInsets.all(AuraSpacing.xl),
                        child: Text(l10n.generatedFileGone, textAlign: TextAlign.center, style: const TextStyle(color: _onBackdrop)),
                      ),
                    )
                  : bytes.when(
                      loading: () => const Center(child: CircularProgressIndicator()),
                      error: (_, _) => Center(
                        child: Padding(
                          padding: const EdgeInsets.all(AuraSpacing.xl),
                          child: Text(
                            l10n.generatedFileDownloadFailed(file.name),
                            textAlign: TextAlign.center,
                            style: const TextStyle(color: _onBackdrop),
                          ),
                        ),
                      ),
                      data: (data) => Stack(
                        children: [
                          Positioned.fill(
                            child: InteractiveViewer(
                              maxScale: 6,
                              child: Center(
                                child: Image.memory(
                                  data,
                                  fit: BoxFit.contain,
                                  semanticLabel: file.name,
                                  errorBuilder: (_, _, _) => const Icon(Icons.broken_image_outlined, color: _onBackdrop, size: 48),
                                ),
                              ),
                            ),
                          ),
                          if (file.aiGenerated)
                            const PositionedDirectional(
                              top: AuraSpacing.md,
                              start: AuraSpacing.md,
                              child: AiMadeBadge(),
                            ),
                        ],
                      ),
                    ),
            ),
            if (onMakeAnother != null && !gone)
              Padding(
                padding: const EdgeInsets.all(AuraSpacing.md),
                child: AuraButton(
                  key: const ValueKey('generated-image-make-another'),
                  label: l10n.generatedImageMakeAnother,
                  icon: Icons.autorenew_rounded,
                  onPressed: () {
                    onMakeAnother!(file);
                    Navigator.of(context).maybePop();
                  },
                ),
              ),
          ],
        ),
      ),
    );
  }
}
