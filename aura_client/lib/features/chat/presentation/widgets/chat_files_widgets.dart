// Files attached to one chat and kept in its context (ADR-082): the + menu's "Attach file", the
// chips while a file is read, the header button with the count, and the "Files in this chat"
// sheet (how much of each file was read, remove). A row opens what AURA read from that file.

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_files/chat_files.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/files/file_words.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'chat_file_read_page.dart';

/// Picks any files and attaches them to [chatId], one after another, saying why any could not be
/// attached. [pickFiles] is a seam for tests.
Future<void> attachChatFiles(
  BuildContext context,
  WidgetRef ref,
  String chatId, {
  Future<List<PlatformFile>> Function()? pickFiles,
}) async {
  final files = await (pickFiles ?? _platformPick)();
  if (files.isEmpty || !context.mounted) return;
  final l10n = context.l10n;
  final caps = ref.read(chatFilesCapabilitiesProvider).value ?? ChatFilesCapabilities.off;
  final notifier = ref.read(chatFilesProvider(chatId).notifier);
  for (final file in files) {
    final bytes = file.bytes;
    String? problem;
    if (bytes == null) {
      problem = l10n.chatFileAttachFailed(file.name);
    } else if (caps.maxFileBytes > 0 && bytes.length > caps.maxFileBytes) {
      problem = l10n.chatFileTooLarge(file.name, (caps.maxFileBytes / (1024 * 1024)).round());
    } else {
      final failure = await notifier.attach(file.name, bytes);
      problem = switch (failure) {
        null => null,
        ChatFileAttachFailure.tooLarge =>
          l10n.chatFileTooLarge(file.name, (caps.maxFileBytes / (1024 * 1024)).round()),
        ChatFileAttachFailure.chatFull => l10n.chatFilesFull,
        ChatFileAttachFailure.storageFull => l10n.chatFilesStorageFull,
        ChatFileAttachFailure.unreadable => l10n.chatFileUnreadable(file.name),
        ChatFileAttachFailure.other => l10n.chatFileAttachFailed(file.name),
      };
    }
    if (problem != null && context.mounted) {
      AuraSnackbar.show(context, message: problem, kind: AuraSnackbarKind.error);
    }
  }
}

Future<List<PlatformFile>> _platformPick() async {
  final picked = await FilePicker.platform.pickFiles(allowMultiple: true, withData: true);
  return picked?.files ?? const <PlatformFile>[];
}

/// Chips for files still being read, above the message box.
class ChatFilesUploadingStrip extends ConsumerWidget {
  const ChatFilesUploadingStrip({super.key, required this.conversationId});

  final String conversationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final uploading = ref.watch(chatFilesProvider(conversationId)).value?.uploading ?? const <String>[];
    if (uploading.isEmpty) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
      child: Wrap(
        spacing: AuraSpacing.sm,
        runSpacing: AuraSpacing.sm,
        children: [
          for (final name in uploading)
            Chip(
              key: ValueKey('chat-file-uploading-$name'),
              avatar: const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)),
              label: Text(context.l10n.chatFileReading(name), overflow: TextOverflow.ellipsis),
              backgroundColor: palette.surfaceVariant,
            ),
        ],
      ),
    );
  }
}

/// The header button: how many files the chat holds; opens [ChatFilesSheet]. Nothing when the
/// server does not keep chat files or the chat has none.
class ChatFilesButton extends ConsumerWidget {
  const ChatFilesButton({super.key, required this.conversationId, this.compact = false});

  final String conversationId;

  /// The clip with a count badge, for a phone's top bar, where the chat's title needs the room
  /// (2026-12-20).
  final bool compact;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final listing = ref.watch(chatFilesProvider(conversationId)).value;
    final count = listing?.files.length ?? 0;
    if (count == 0) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final label = context.l10n.chatFilesCount(count);
    if (compact) {
      return Semantics(
        button: true,
        label: '${context.l10n.chatFilesTitle}: $label',
        excludeSemantics: true,
        child: IconButton(
            key: const ValueKey('chat-files-button'),
            tooltip: label,
            constraints: const BoxConstraints(minWidth: 40, minHeight: 44),
            padding: EdgeInsets.zero,
            onPressed: () => showChatFilesSheet(context, conversationId),
            icon: Badge(
              label: Text(count.toString()),
              backgroundColor: palette.brand,
              textColor: palette.onBrand,
              child: Icon(Icons.attach_file, size: 20, color: palette.brandOnSurfaceText),
            ),
          ),
      );
    }
    return Semantics(
      button: true,
      label: '${context.l10n.chatFilesTitle}: $label',
      child: TextButton.icon(
        key: const ValueKey('chat-files-button'),
        style: TextButton.styleFrom(
          minimumSize: const Size(44, 44),
          foregroundColor: palette.brandOnSurfaceText,
        ),
        icon: const Icon(Icons.attach_file, size: 18),
        label: Text(label),
        onPressed: () => showChatFilesSheet(context, conversationId),
      ),
    );
  }
}

Future<void> showChatFilesSheet(BuildContext context, String conversationId) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => ChatFilesSheet(conversationId: conversationId),
  );
}

class ChatFilesSheet extends ConsumerWidget {
  const ChatFilesSheet({super.key, required this.conversationId, this.pickFiles});

  final String conversationId;
  final Future<List<PlatformFile>> Function()? pickFiles;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final listing = ref.watch(chatFilesProvider(conversationId)).value ?? ChatFilesListing.empty;
    final caps = ref.watch(chatFilesCapabilitiesProvider).value ?? ChatFilesCapabilities.off;
    final textTheme = Theme.of(context).textTheme;
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(child: Text(l10n.chatFilesTitle, style: textTheme.titleLarge)),
                if (listing.maxFiles > 0)
                  Text(l10n.chatFilesOfMax(listing.files.length, listing.maxFiles),
                      style: textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
              ],
            ),
            const SizedBox(height: AuraSpacing.md),
            Semantics(
              label: l10n.chatFilesRoom((listing.usedShare * 100).round()),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(AuraRadius.sm),
                child: LinearProgressIndicator(
                  key: const ValueKey('chat-files-room'),
                  value: listing.usedShare.clamp(0, 1),
                  minHeight: 8,
                  backgroundColor: palette.surfaceVariant,
                ),
              ),
            ),
            const SizedBox(height: AuraSpacing.xs),
            ExcludeSemantics(
              child: Text(l10n.chatFilesRoom((listing.usedShare * 100).round()),
                  style: textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
            ),
            const SizedBox(height: AuraSpacing.sm),
            Flexible(
              child: ListView(
                shrinkWrap: true,
                children: [
                  for (final file in listing.files)
                    // A server from before ADR-095 has nothing more to show about a file.
                    caps.anyType && file.details.isKnown
                        ? _AnyFileRow(conversationId: conversationId, file: file)
                        : _ChatFileRow(conversationId: conversationId, file: file),
                ],
              ),
            ),
            const SizedBox(height: AuraSpacing.md),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.lock_outline, size: 16, color: palette.textSecondary),
                const SizedBox(width: AuraSpacing.sm),
                Expanded(
                  child: Text(caps.anyType ? l10n.chatFilesKeptNote : l10n.chatFilesPrivacyNote,
                      style: textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
                ),
              ],
            ),
            const SizedBox(height: AuraSpacing.md),
            FilledButton.icon(
              key: const ValueKey('chat-files-attach'),
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
              onPressed: listing.isFull
                  ? null
                  : () => attachChatFiles(context, ref, conversationId, pickFiles: pickFiles),
              icon: const Icon(Icons.attach_file),
              label: Text(listing.isFull ? l10n.chatFilesFull : l10n.chatAttachFile),
            ),
          ],
        ),
      ),
    );
  }
}

/// How one file's card reads: the state line and its color.
@visibleForTesting
FileState chatFileState(AppLocalizations l10n, ChatFile file) {
  final read = fileReadState(l10n, file.status, file.details, state: file.state);
  if (file.isReading || file.isNameOnly) return read;
  if (file.mode == ChatFileMode.leftOut) return (text: l10n.chatFileModeLeftOut, tone: FileTone.warning);
  // Read whole, but too long for one answer: what matters next is that the totals still hold.
  if (file.mode == ChatFileMode.parts && read.tone == FileTone.good) {
    final totals = file.details.totals > 0 ? '. ${l10n.fileTotalsCover(file.details.rows)}' : '';
    return (text: '${l10n.chatFilePartsShort}$totals', tone: FileTone.partial);
  }
  return read;
}

/// A file of any type: its real type, one plain line on what AURA got from it, and a tap to see it.
class _AnyFileRow extends ConsumerWidget {
  const _AnyFileRow({required this.conversationId, required this.file});

  final String conversationId;
  final ChatFile file;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final textTheme = Theme.of(context).textTheme;
    final state = chatFileState(l10n, file);
    final color = fileToneColor(palette, state.tone);
    return Row(
      key: ValueKey('chat-file-${file.id}'),
      children: [
        Expanded(
          child: Semantics(
            button: true,
            hint: l10n.chatFileOpen(file.name),
            child: InkWell(
              key: ValueKey('chat-file-open-${file.id}'),
              borderRadius: BorderRadius.circular(AuraRadius.sm),
              onTap: () => openChatFileRead(context, conversationId, file),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
                child: Row(
                  children: [
                    Icon(fileIcon(file.details),
                        color: state.tone == FileTone.warning ? palette.danger : palette.brandOnSurfaceText),
                    const SizedBox(width: AuraSpacing.md),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(file.name, style: textTheme.titleSmall, overflow: TextOverflow.ellipsis),
                          Text([fileSize(l10n, file.bytes), fileTypeLine(l10n, file.details)].join(' · '),
                              style: textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
                          Text(state.text, style: textTheme.bodySmall?.copyWith(color: color)),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
        _RemoveFileButton(conversationId: conversationId, file: file),
      ],
    );
  }
}

class _RemoveFileButton extends ConsumerWidget {
  const _RemoveFileButton({required this.conversationId, required this.file});

  final String conversationId;
  final ChatFile file;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return IconButton(
      tooltip: l10n.chatFileRemove(file.name),
      icon: const Icon(Icons.delete_outline),
      onPressed: () async {
        final ok = await ref.read(chatFilesProvider(conversationId).notifier).remove(file.id);
        if (!ok && context.mounted) {
          AuraSnackbar.show(context, message: l10n.chatFileRemoveFailed(file.name), kind: AuraSnackbarKind.error);
        }
      },
    );
  }
}

/// The switch that also saves a file's text to Knowledge.
class ChatFileKnowledgeSwitch extends ConsumerWidget {
  const ChatFileKnowledgeSwitch({super.key, required this.conversationId, required this.file});

  final String conversationId;
  final ChatFile file;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return SwitchListTile.adaptive(
      key: ValueKey('chat-file-knowledge-${file.id}'),
      contentPadding: EdgeInsets.zero,
      dense: true,
      title: Text(file.inKnowledge ? l10n.chatFileSavedToKnowledge : l10n.chatFileAlsoKnowledge,
          style: Theme.of(context).textTheme.bodyMedium),
      value: file.inKnowledge,
      // Saved once, it stays in Knowledge: removing it is done from Knowledge itself.
      onChanged: file.inKnowledge
          ? null
          : (_) async {
              final ok = await ref.read(chatFilesProvider(conversationId).notifier).saveToKnowledge(file.id);
              if (!ok && context.mounted) {
                AuraSnackbar.show(context,
                    message: l10n.chatFileKnowledgeFailed(file.name), kind: AuraSnackbarKind.error);
              }
            },
    );
  }
}

/// A file on a server from before ADR-095: its size, and how it reaches an answer.
class _ChatFileRow extends ConsumerWidget {
  const _ChatFileRow({required this.conversationId, required this.file});

  final String conversationId;
  final ChatFile file;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final textTheme = Theme.of(context).textTheme;
    final (how, color) = switch (file.mode) {
      ChatFileMode.whole => (l10n.chatFileModeWhole, palette.success),
      ChatFileMode.parts => (l10n.chatFileModeParts, palette.warning),
      ChatFileMode.leftOut => (l10n.chatFileModeLeftOut, palette.danger),
      ChatFileMode.unknown => ('', palette.textSecondary),
    };
    return Padding(
      key: ValueKey('chat-file-${file.id}'),
      padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(file.isImageDescription ? Icons.image_outlined : Icons.description_outlined,
                  color: palette.brandOnSurfaceText),
              const SizedBox(width: AuraSpacing.md),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(file.name, style: textTheme.titleSmall, overflow: TextOverflow.ellipsis),
                    Text(fileSize(l10n, file.bytes), style: textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
                    if (how.isNotEmpty) Text(how, style: textTheme.bodySmall?.copyWith(color: color)),
                  ],
                ),
              ),
              _RemoveFileButton(conversationId: conversationId, file: file),
            ],
          ),
          if (!file.isImageDescription)
            Padding(
              padding: const EdgeInsetsDirectional.only(start: 40),
              child: ChatFileKnowledgeSwitch(conversationId: conversationId, file: file),
            ),
        ],
      ),
    );
  }
}

/// The line under an answer about the chat's files (ADR-082): read, partly read, or left out
/// because no model allowed to see private content was free. Null when the chat has no files.
String? chatFilesNote(AppLocalizations l10n, TurnMeta meta) {
  if (meta.chatFiles.isEmpty) return null;
  if (meta.degradedReasons.contains('chat_files_skipped')) return l10n.chatTurnFilesSkipped;
  if (meta.chatFiles.every((f) => f.reason.isNotEmpty)) return null;
  final used = meta.chatFiles.where((f) => f.mode != ChatFileMode.leftOut).length;
  final parts = meta.chatFiles.any((f) => f.mode == ChatFileMode.parts);
  if (used == 0) return l10n.chatTurnFilesNoRoom;
  return parts ? l10n.chatTurnFilesReadSomeInParts(used) : l10n.chatTurnFilesRead(used);
}
