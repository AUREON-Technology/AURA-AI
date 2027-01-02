// "What AURA read": the text the server got out of one file of a chat, so the person can check it
// before they trust an answer (ADR-095). A file AURA can't read says so, with a way to get it read.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_files/chat_files.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/files/file_words.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'chat_files_widgets.dart';

Future<void> openChatFileRead(BuildContext context, String conversationId, ChatFile file) =>
    Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => ChatFileReadPage(conversationId: conversationId, file: file)),
    );

class ChatFileReadPage extends ConsumerStatefulWidget {
  const ChatFileReadPage({super.key, required this.conversationId, required this.file});

  final String conversationId;

  /// The file as the sheet knew it. The page follows it while it is being read.
  final ChatFile file;

  @override
  ConsumerState<ChatFileReadPage> createState() => _ChatFileReadPageState();
}

class _ChatFileReadPageState extends ConsumerState<ChatFileReadPage> {
  /// The parts read so far, in order. Kept apart so a long file is laid out as it is scrolled to.
  final List<String> _parts = [];
  int? _next = 0;
  bool _loading = false;
  AuraFailure? _failure;

  @override
  void initState() {
    super.initState();
    if (!widget.file.isReading && !widget.file.isNameOnly) unawaited(_more());
  }

  Future<void> _more() async {
    final from = _next;
    if (from == null || _loading) return;
    setState(() {
      _loading = true;
      _failure = null;
    });
    try {
      final part = await ref.read(chatFilesClientProvider).read(widget.conversationId, widget.file.id, offset: from);
      if (!mounted) return;
      setState(() {
        _parts.addAll(_paragraphs(part.text));
        _next = part.nextOffset;
        _loading = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _failure = AuraFailure.from(error);
        _loading = false;
      });
    }
  }

  /// Pieces short enough to lay out one at a time, cut where a line ends.
  static List<String> _paragraphs(String text) {
    const size = 1500;
    final out = <String>[];
    var start = 0;
    while (start < text.length) {
      var end = start + size;
      if (end < text.length) {
        final line = text.lastIndexOf('\n', end);
        if (line > start) end = line + 1;
      } else {
        end = text.length;
      }
      out.add(text.substring(start, end).trimRight());
      start = end;
    }
    return out;
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final textTheme = Theme.of(context).textTheme;
    final listing = ref.watch(chatFilesProvider(widget.conversationId)).value;
    final file = listing?.files.where((f) => f.id == widget.file.id).firstOrNull ?? widget.file;
    // Reading finished while this page was open.
    ref.listen(chatFilesProvider(widget.conversationId), (_, now) {
      final current = now.value?.files.where((f) => f.id == widget.file.id).firstOrNull;
      if (current != null && !current.isReading && !current.isNameOnly && _parts.isEmpty) unawaited(_more());
    });
    final state = fileReadState(l10n, file.status, file.details, state: file.state);
    final details = file.details;
    final heard = details.family == 'audio' || details.family == 'video';
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        title: Text(l10n.fileReadTitle, style: textTheme.titleLarge),
      ),
      body: SafeArea(
        child: AuraReadableWidth(
          enabled: true,
          child: CustomScrollView(
            key: const ValueKey('chat-file-read'),
            slivers: [
              SliverPadding(
                padding: const EdgeInsets.all(AuraSpacing.lg),
                sliver: SliverList.list(
                  children: [
                    Text(file.name, style: textTheme.titleMedium),
                    const SizedBox(height: AuraSpacing.xs),
                    Text([fileSize(l10n, file.bytes), fileTypeLine(l10n, details)].join(' · '),
                        style: textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
                    const SizedBox(height: AuraSpacing.xs),
                    Text(
                      state.text,
                      key: const ValueKey('chat-file-read-state'),
                      style: textTheme.bodySmall?.copyWith(color: fileToneColor(palette, state.tone)),
                    ),
                    if (file.isReading) ...[
                      const SizedBox(height: AuraSpacing.lg),
                      LinearProgressIndicator(
                        value: details.progressTotal > 0
                            ? (details.progressDone / details.progressTotal).clamp(0, 1).toDouble()
                            : null,
                        backgroundColor: palette.surfaceVariant,
                      ),
                      const SizedBox(height: AuraSpacing.md),
                      Text(l10n.fileReadStill, style: textTheme.bodyMedium),
                    ] else if (file.isNameOnly) ...[
                      const SizedBox(height: AuraSpacing.lg),
                      _NameOnly(file: file),
                    ],
                    if (details.members.isNotEmpty) ...[
                      const SizedBox(height: AuraSpacing.lg),
                      Text(l10n.fileReadInside, style: textTheme.titleSmall),
                      const SizedBox(height: AuraSpacing.sm),
                      for (final member in details.members)
                        Padding(
                          padding: const EdgeInsets.only(bottom: AuraSpacing.xs),
                          child: Row(
                            children: [
                              Icon(
                                member.status == 'unreadable' ? Icons.visibility_off_outlined : Icons.check,
                                size: 16,
                                color: member.status == 'unreadable' ? palette.textSecondary : palette.success,
                              ),
                              const SizedBox(width: AuraSpacing.sm),
                              Expanded(
                                child: Text(member.name, overflow: TextOverflow.ellipsis, style: textTheme.bodySmall),
                              ),
                            ],
                          ),
                        ),
                    ],
                  ],
                ),
              ),
              if (_parts.isNotEmpty)
                SliverPadding(
                  padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg),
                  sliver: SliverList.builder(
                    itemCount: _parts.length,
                    itemBuilder: (_, i) => Padding(
                      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
                      // The file's own direction, not the app's: an Arabic file in an English app
                      // still reads from the right.
                      child: SelectableText(_parts[i], textDirection: textDirectionOf(_parts[i])),
                    ),
                  ),
                ),
              SliverPadding(
                padding: const EdgeInsets.all(AuraSpacing.lg),
                sliver: SliverList.list(
                  children: [
                    if (_loading) const Center(child: CircularProgressIndicator()),
                    if (_failure case final failure?)
                      AuraFailureView(failure: failure, showDetail: false, onRetry: () => unawaited(_more())),
                    if (!_loading && _failure == null && _parts.isNotEmpty && _next != null)
                      AuraButton(
                        key: const ValueKey('chat-file-read-more'),
                        label: l10n.fileReadMore,
                        variant: AuraButtonVariant.secondary,
                        onPressed: () => unawaited(_more()),
                      ),
                    if (_parts.isNotEmpty) ...[
                      if (heard || details.wordsOnly) ...[
                        const SizedBox(height: AuraSpacing.md),
                        Text(heard ? l10n.fileReadSpeechNote : l10n.fileReadScanNote,
                            style: textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
                      ],
                      const SizedBox(height: AuraSpacing.sm),
                      ChatFileKnowledgeSwitch(conversationId: widget.conversationId, file: file),
                    ],
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Right to left when the first letter with a direction is Arabic or Hebrew.
@visibleForTesting
TextDirection textDirectionOf(String text) {
  for (final rune in text.runes) {
    if (rune >= 0x0590 && rune <= 0x08FF || rune >= 0xFB1D && rune <= 0xFEFC) return TextDirection.rtl;
    if (rune >= 0x41 && rune <= 0x5A || rune >= 0x61 && rune <= 0x7A || rune >= 0xC0 && rune <= 0x24F) {
      return TextDirection.ltr;
    }
  }
  return TextDirection.ltr;
}

/// A file kept by its name: what is known about it, and how to have it read.
class _NameOnly extends StatelessWidget {
  const _NameOnly({required this.file});

  final ChatFile file;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final textTheme = Theme.of(context).textTheme;
    final details = file.details;
    final disguised = details.reason == 'program' && details.claimed.isNotEmpty;
    final advice = fileAdvice(l10n, details);
    final rows = [
      (l10n.fileReadType, fileTypeName(l10n, details)),
      (l10n.fileReadSize, fileSize(l10n, file.bytes)),
      if (file.createdAt case final at?) (l10n.fileReadAdded, fileAdded(l10n, at)),
      if (advice != null) (l10n.fileReadAdvice, advice),
    ];
    return Column(
      key: const ValueKey('chat-file-name-only'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          disguised ? l10n.fileReadProgramWarning(details.claimed.toUpperCase()) : l10n.fileReadNothing,
          style: textTheme.bodyMedium?.copyWith(color: disguised ? palette.danger : null),
        ),
        const SizedBox(height: AuraSpacing.md),
        AuraCard(
          padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg, vertical: AuraSpacing.sm),
          child: Column(
            children: [
              for (final (label, value) in rows)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      SizedBox(
                        width: 112,
                        child: Text(label, style: textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
                      ),
                      Expanded(child: Text(value, style: textTheme.bodyMedium)),
                    ],
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }
}
