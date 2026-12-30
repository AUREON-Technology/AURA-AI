// The cards a reply draws for the files its turn made (ADR-084), one under the answer for each:
// a document, sheet or Markdown file as a type tile with Open and Download; an image or chart as
// its picture, full width; a video as its poster with a play button.

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:video_player/video_player.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/generated_file.dart';
import '../data/generated_files_repository.dart';
import 'generated_file_actions.dart';
import 'platform/video_source.dart';

/// The facts under a file's name: "PDF · 1 page · 184 KB", "PNG · 1024 × 576 · 1.2 MB",
/// "MP4 · 0:20 · 3.4 MB".
String generatedFileMeta(AppLocalizations l10n, GeneratedFile file) {
  return [
    if (file.typeLabel.isNotEmpty) file.typeLabel,
    if (file.pageCount != null && file.kind == 'document') l10n.generatedFilePages(file.pageCount!),
    if (file.isVideo && file.durationS != null) formatDuration(file.durationS!),
    if (file.isImageLike && file.width != null && file.height != null) '${file.width} × ${file.height}',
    if (file.sizeBytes > 0) formatFileBytes(file.sizeBytes),
  ].join(' · ');
}

IconData generatedFileIcon(GeneratedFile file) => switch (file.kind) {
      'sheet' => Icons.table_chart_outlined,
      'text' => Icons.notes_rounded,
      'chart' => Icons.insert_chart_outlined,
      'image' => Icons.image_outlined,
      'video' => Icons.movie_outlined,
      _ => file.extension == 'pdf' ? Icons.picture_as_pdf_outlined : Icons.description_outlined,
    };

/// Every file of a reply, in the order the turn made them.
class GeneratedFilesList extends StatelessWidget {
  const GeneratedFilesList({super.key, required this.files, this.onMakeAnother});

  final List<GeneratedFile> files;
  final ValueChanged<GeneratedFile>? onMakeAnother;

  @override
  Widget build(BuildContext context) {
    if (files.isEmpty) return const SizedBox.shrink();
    return Column(
      key: const ValueKey('generated-files'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [for (final f in files) GeneratedFileCard(file: f, onMakeAnother: onMakeAnother)],
    );
  }
}

/// One made file under the answer.
class GeneratedFileCard extends ConsumerWidget {
  const GeneratedFileCard({super.key, required this.file, this.onMakeAnother, this.now});

  final GeneratedFile file;

  /// For an image: sends "Make another version of `name`" to the chat. Offered in the full view.
  final ValueChanged<GeneratedFile>? onMakeAnother;

  /// The clock, for tests of an expired file.
  final DateTime? now;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final gone = ref.watch(goneGeneratedFilesProvider).contains(file.id) || file.expiredAt(now ?? DateTime.now());
    final Widget body;
    if (gone) {
      body = _GoneRow(file: file);
    } else if (file.isImageLike) {
      body = _ImageBody(file: file, onMakeAnother: onMakeAnother);
    } else if (file.isVideo) {
      body = _VideoBody(file: file);
    } else {
      body = _DocumentBody(file: file);
    }
    return Container(
      key: ValueKey('generated-file-${file.id}'),
      width: double.infinity,
      margin: const EdgeInsets.only(top: AuraSpacing.sm),
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        border: Border.all(color: palette.border),
      ),
      child: body,
    );
  }
}

/// The file's name and its facts, one under the other.
class _NameAndMeta extends StatelessWidget {
  const _NameAndMeta({required this.file});

  final GeneratedFile file;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          file.name,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600, color: palette.textPrimary),
        ),
        const SizedBox(height: 2),
        Text(
          generatedFileMeta(context.l10n, file),
          key: ValueKey('generated-file-meta-${file.id}'),
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(fontSize: 12, color: palette.textSecondary),
        ),
      ],
    );
  }
}

/// A square tile for a file: its preview picture when the server has one, else its type icon and
/// label.
class GeneratedFileTile extends ConsumerWidget {
  const GeneratedFileTile({super.key, required this.file, this.size = 48});

  final GeneratedFile file;
  final double size;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final preview = file.hasPreview ? ref.watch(generatedFilePreviewProvider(file.id)).value : null;
    return ClipRRect(
      borderRadius: BorderRadius.circular(AuraRadius.sm),
      child: Container(
        width: size,
        height: size,
        color: palette.surface,
        alignment: Alignment.center,
        child: preview != null
            ? Image.memory(
                preview,
                width: size,
                height: size,
                fit: BoxFit.cover,
                excludeFromSemantics: true,
                errorBuilder: (_, _, _) => Icon(generatedFileIcon(file), size: size * 0.45, color: palette.textDisabled),
              )
            : Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(generatedFileIcon(file), size: size * 0.45, color: palette.brandOnSurfaceText),
                  if (file.typeLabel.isNotEmpty && size >= 44)
                    Text(
                      file.typeLabel,
                      maxLines: 1,
                      style: TextStyle(fontSize: 9, fontWeight: FontWeight.w700, color: palette.textSecondary),
                    ),
                ],
              ),
      ),
    );
  }
}

class _DocumentBody extends ConsumerWidget {
  const _DocumentBody({required this.file});

  final GeneratedFile file;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return Padding(
      padding: const EdgeInsets.all(AuraSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              GeneratedFileTile(file: file),
              const SizedBox(width: AuraSpacing.md),
              Expanded(child: _NameAndMeta(file: file)),
            ],
          ),
          const SizedBox(height: AuraSpacing.sm),
          Wrap(
            spacing: AuraSpacing.sm,
            runSpacing: AuraSpacing.xs,
            children: [
              AuraButton(
                key: ValueKey('generated-file-open-${file.id}'),
                label: l10n.generatedFileOpen,
                icon: Icons.open_in_new_rounded,
                variant: AuraButtonVariant.secondary,
                onPressed: () => openGeneratedFile(context, ref, file),
              ),
              AuraButton(
                key: ValueKey('generated-file-download-${file.id}'),
                label: l10n.generatedFileDownload,
                icon: Icons.download_rounded,
                variant: AuraButtonVariant.ghost,
                onPressed: () => downloadGeneratedFile(context, ref, file),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// The "AI-made" mark on an image the image model made.
class AiMadeBadge extends StatelessWidget {
  const AiMadeBadge({super.key});

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Container(
      key: const ValueKey('generated-file-ai-made'),
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 2),
      decoration: BoxDecoration(
        color: palette.surface.withValues(alpha: 0.92),
        borderRadius: BorderRadius.circular(AuraRadius.pill),
        border: Border.all(color: palette.border),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.auto_awesome, size: 12, color: palette.brandOnSurfaceText),
          const SizedBox(width: AuraSpacing.xs),
          Text(context.l10n.generatedFileAiMade, style: TextStyle(fontSize: 11, color: palette.textPrimary)),
        ],
      ),
    );
  }
}

/// The server's preview picture of a file, filling its box; a plain icon while it loads or when
/// there is none.
class GeneratedFilePicture extends ConsumerWidget {
  const GeneratedFilePicture({super.key, required this.file});

  final GeneratedFile file;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final preview = file.hasPreview ? ref.watch(generatedFilePreviewProvider(file.id)) : null;
    final bytes = preview?.value;
    if (bytes != null) {
      return Image.memory(
        bytes,
        fit: BoxFit.cover,
        width: double.infinity,
        semanticLabel: file.name,
        errorBuilder: (_, _, _) => Icon(generatedFileIcon(file), size: 40, color: palette.textDisabled),
      );
    }
    return Container(
      color: palette.surface,
      alignment: Alignment.center,
      child: preview != null && preview.isLoading
          ? const SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2))
          : Icon(generatedFileIcon(file), size: 40, color: palette.textDisabled),
    );
  }
}

double _aspect(GeneratedFile file, double fallback) {
  final w = file.width, h = file.height;
  if (w == null || h == null || w <= 0 || h <= 0) return fallback;
  // A very tall picture would push the answer off a phone screen.
  return (w / h).clamp(0.6, 3.0);
}

class _ImageBody extends ConsumerWidget {
  const _ImageBody({required this.file, this.onMakeAnother});

  final GeneratedFile file;
  final ValueChanged<GeneratedFile>? onMakeAnother;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Stack(
          children: [
            AspectRatio(
              aspectRatio: _aspect(file, 1),
              child: Material(
                type: MaterialType.transparency,
                child: InkWell(
                  key: ValueKey('generated-file-picture-${file.id}'),
                  onTap: () => openGeneratedFile(context, ref, file, onMakeAnother: onMakeAnother),
                  child: GeneratedFilePicture(file: file),
                ),
              ),
            ),
            if (file.aiGenerated)
              const PositionedDirectional(top: AuraSpacing.sm, start: AuraSpacing.sm, child: AiMadeBadge()),
          ],
        ),
        Padding(
          padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.xs, AuraSpacing.sm),
          child: Row(
            children: [
              Expanded(child: _NameAndMeta(file: file)),
              IconButton(
                key: ValueKey('generated-file-download-${file.id}'),
                tooltip: l10n.generatedFileDownload,
                icon: const Icon(Icons.download_rounded),
                onPressed: () => downloadGeneratedFile(context, ref, file),
              ),
              PopupMenuButton<String>(
                key: ValueKey('generated-file-more-${file.id}'),
                tooltip: l10n.generatedFileMore,
                icon: const Icon(Icons.more_vert),
                onSelected: (choice) {
                  if (choice == 'report') reportGeneratedFile(context, ref, file);
                  if (choice == 'delete') deleteGeneratedFile(context, ref, file);
                },
                itemBuilder: (_) => [
                  PopupMenuItem(
                    value: 'report',
                    child: Text(file.kind == 'image' ? l10n.generatedImageReport : l10n.generatedFileReport),
                  ),
                  PopupMenuItem(
                    value: 'delete',
                    child: Text(file.kind == 'image' ? l10n.generatedImageDelete : l10n.generatedFileDelete),
                  ),
                ],
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _VideoBody extends ConsumerStatefulWidget {
  const _VideoBody({required this.file});

  final GeneratedFile file;

  @override
  ConsumerState<_VideoBody> createState() => _VideoBodyState();
}

class _VideoBodyState extends ConsumerState<_VideoBody> {
  VideoPlayerController? _controller;
  bool _loading = false;

  @override
  void dispose() {
    _controller?.dispose();
    super.dispose();
  }

  Future<void> _play() async {
    final file = widget.file;
    if (!playsVideoInline) {
      // The desktop builds have no player of their own: the system player opens it.
      await openGeneratedFile(context, ref, file);
      return;
    }
    final existing = _controller;
    if (existing != null) {
      existing.value.isPlaying ? await existing.pause() : await existing.play();
      if (mounted) setState(() {});
      return;
    }
    setState(() => _loading = true);
    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.maybeOf(context);
    final bytes = await fetchGeneratedFile(context, ref, file);
    if (bytes == null || !mounted) {
      if (mounted) setState(() => _loading = false);
      return;
    }
    try {
      final controller = await videoControllerFor(id: file.id, bytes: bytes);
      await controller.initialize();
      controller.addListener(_onTick);
      if (!mounted) {
        await controller.dispose();
        return;
      }
      setState(() {
        _controller = controller;
        _loading = false;
      });
      await controller.play();
    } catch (_) {
      if (mounted) setState(() => _loading = false);
      messenger?.showSnackBar(SnackBar(content: Text(l10n.generatedFileVideoFailed)));
    }
  }

  void _onTick() {
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final file = widget.file;
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final controller = _controller;
    final playing = controller?.value.isPlaying ?? false;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        AspectRatio(
          aspectRatio: controller != null ? controller.value.aspectRatio : _aspect(file, 16 / 9),
          child: Stack(
            fit: StackFit.expand,
            children: [
              if (controller != null) VideoPlayer(controller) else GeneratedFilePicture(file: file),
              Center(
                child: _loading
                    ? const CircularProgressIndicator()
                    : (playing
                        ? const SizedBox.shrink()
                        : Material(
                            color: palette.surface.withValues(alpha: 0.85),
                            shape: const CircleBorder(),
                            child: IconButton(
                              key: ValueKey('generated-file-play-${file.id}'),
                              tooltip: l10n.generatedFilePlayVideo,
                              iconSize: 36,
                              constraints: const BoxConstraints(minWidth: 56, minHeight: 56),
                              icon: Icon(Icons.play_arrow_rounded, color: palette.textPrimary),
                              onPressed: _play,
                            ),
                          )),
              ),
              // Tap the playing video to pause it.
              if (playing)
                Positioned.fill(
                  child: Material(
                    type: MaterialType.transparency,
                    child: InkWell(onTap: _play),
                  ),
                ),
              if (file.durationS != null && controller == null)
                PositionedDirectional(
                  bottom: AuraSpacing.sm,
                  end: AuraSpacing.sm,
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 2),
                    decoration: BoxDecoration(
                      color: palette.surface.withValues(alpha: 0.9),
                      borderRadius: BorderRadius.circular(AuraRadius.sm),
                    ),
                    child: Text(
                      formatDuration(file.durationS!),
                      key: ValueKey('generated-file-duration-${file.id}'),
                      textDirection: TextDirection.ltr,
                      style: TextStyle(fontSize: 11, color: palette.textPrimary),
                    ),
                  ),
                ),
            ],
          ),
        ),
        if (controller != null) VideoProgressIndicator(controller, allowScrubbing: true),
        Padding(
          padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.xs, AuraSpacing.sm),
          child: Row(
            children: [
              Expanded(child: _NameAndMeta(file: file)),
              IconButton(
                key: ValueKey('generated-file-download-${file.id}'),
                tooltip: l10n.generatedFileDownload,
                icon: const Icon(Icons.download_rounded),
                onPressed: () => downloadGeneratedFile(context, ref, file),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _GoneRow extends StatelessWidget {
  const _GoneRow({required this.file});

  final GeneratedFile file;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.all(AuraSpacing.md),
      child: Row(
        children: [
          Icon(Icons.hide_source_outlined, size: 20, color: palette.textDisabled),
          const SizedBox(width: AuraSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(file.name, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(color: palette.textSecondary)),
                Text(
                  context.l10n.generatedFileGone,
                  key: ValueKey('generated-file-gone-${file.id}'),
                  style: TextStyle(fontSize: 12, color: palette.textSecondary),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
