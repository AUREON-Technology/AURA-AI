// Two entries of a conversation's menu in the chat list that talk to the server's record of the
// session (`data/session_client.dart`): its checkpoint, and an export of its transcript.
//
// The export reuses the account export's save seam (`saveDownloadProvider`), so it works wherever
// that does -- a save dialog on the apps, a browser download on the web.

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart' show saveDownloadProvider;
import 'package:aura_client/l10n/l10n.dart';

import '../../data/session_client.dart';

// ---------------------------------------------------------------------------------------------
// Checkpoint

Future<void> showCheckpointSheet(BuildContext context, String conversationId) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => ConversationCheckpointSheet(conversationId: conversationId),
  );
}

class ConversationCheckpointSheet extends ConsumerStatefulWidget {
  const ConversationCheckpointSheet({super.key, required this.conversationId});

  final String conversationId;

  @override
  ConsumerState<ConversationCheckpointSheet> createState() => _ConversationCheckpointSheetState();
}

class _ConversationCheckpointSheetState extends ConsumerState<ConversationCheckpointSheet> {
  bool _loading = true;
  bool _saving = false;
  SessionCheckpoint? _checkpoint;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final found = await ref.read(sessionClientProvider).checkpoint(widget.conversationId);
      if (!mounted) return;
      setState(() {
        _checkpoint = found;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = AuraFailure.from(e).message;
        _loading = false;
      });
    }
  }

  Future<void> _save() async {
    final l10n = context.l10n;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final written = await ref.read(sessionClientProvider).writeCheckpoint(widget.conversationId);
      if (!mounted) return;
      setState(() => _checkpoint = written);
      AuraSnackbar.show(context, message: l10n.chatCheckpointSaved, kind: AuraSnackbarKind.success);
    } catch (e) {
      if (!mounted) return;
      // 404 here means the server holds nothing of this chat yet (it was never answered, or its
      // transcript expired): say so rather than a bare "not found".
      setState(() => _error = e is AuraApiError && e.statusCode == 404
          ? l10n.chatCheckpointEmptySession
          : AuraFailure.from(e).message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  String _when(BuildContext context, DateTime at) {
    final loc = MaterialLocalizations.of(context);
    return '${loc.formatMediumDate(at)} ${loc.formatTimeOfDay(TimeOfDay.fromDateTime(at))}';
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final checkpoint = _checkpoint;
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.of(context).size.height * 0.85),
        child: ListView(
          shrinkWrap: true,
          padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
          children: [
            Text(l10n.chatCheckpointTitle, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AuraSpacing.xs),
            Text(l10n.chatCheckpointIntro, style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: AuraSpacing.md),
            if (_loading)
              const Center(child: Padding(padding: EdgeInsets.all(AuraSpacing.lg), child: CircularProgressIndicator()))
            else if (checkpoint == null)
              Text(l10n.chatCheckpointNone, key: const Key('chat-checkpoint-none')),
            if (checkpoint != null) ...[
              _Section(l10n.chatCheckpointDecisions, checkpoint.decisions),
              _Section(l10n.chatCheckpointCompleted, checkpoint.completed),
              _Section(l10n.chatCheckpointBlockers, checkpoint.blockers),
              _Section(l10n.chatCheckpointNextSteps, checkpoint.nextSteps),
              const SizedBox(height: AuraSpacing.sm),
              Text(
                checkpoint.source == 'model' ? l10n.chatCheckpointSourceModel : l10n.chatCheckpointSourceExtractive,
                style: Theme.of(context).textTheme.bodySmall,
              ),
              if (checkpoint.createdAt != null)
                Text(
                  l10n.chatCheckpointMeta(checkpoint.coversMessages, _when(context, checkpoint.createdAt!)),
                  style: Theme.of(context).textTheme.bodySmall,
                ),
            ],
            if (_error != null)
              Padding(
                padding: const EdgeInsets.only(top: AuraSpacing.sm),
                child: Text(
                  _error!,
                  key: const Key('chat-checkpoint-error'),
                  style: TextStyle(color: AuraPalette.of(context).danger),
                ),
              ),
            const SizedBox(height: AuraSpacing.md),
            AuraButton(
              key: const Key('chat-checkpoint-save'),
              label: checkpoint == null ? l10n.chatCheckpointSave : l10n.chatCheckpointUpdate,
              icon: Icons.bookmark_add_outlined,
              expand: true,
              loading: _saving,
              onPressed: _loading || _saving ? null : _save,
            ),
          ],
        ),
      ),
    );
  }
}

/// A list marker, not a user-facing word, so it is not routed through the l10n files.
const _bullet = '\u2022 ';

class _Section extends StatelessWidget {
  const _Section(this.title, this.items);

  final String title;
  final List<String> items;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return Padding(
      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: Theme.of(context).textTheme.labelLarge),
          if (items.isEmpty)
            Text(l10n.chatCheckpointNothingListed, style: Theme.of(context).textTheme.bodySmall)
          else
            for (final item in items)
              Padding(
                padding: const EdgeInsets.only(top: 2),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(_bullet),
                    Expanded(child: Text(item)),
                  ],
                ),
              ),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------
// Export

Future<void> showExportSheet(BuildContext context, String conversationId) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => ConversationExportSheet(conversationId: conversationId),
  );
}

class ConversationExportSheet extends ConsumerStatefulWidget {
  const ConversationExportSheet({super.key, required this.conversationId});

  final String conversationId;

  @override
  ConsumerState<ConversationExportSheet> createState() => _ConversationExportSheetState();
}

class _ConversationExportSheetState extends ConsumerState<ConversationExportSheet> {
  ConversationExportFormat? _busy;

  Future<void> _export(ConversationExportFormat format) async {
    final l10n = context.l10n;
    setState(() => _busy = format);
    try {
      final file = await ref.read(sessionClientProvider).exportConversation(widget.conversationId, format: format);
      final saved = await ref.read(saveDownloadProvider)(
        fileName: file.fileName,
        bytes: file.bytes,
        dialogTitle: l10n.chatExportTitle,
      );
      if (!mounted) return;
      if (saved) {
        // Before the sheet closes: the snackbar belongs to the page's messenger, not to the sheet.
        AuraSnackbar.show(context, message: l10n.chatExportSaved(file.fileName), kind: AuraSnackbarKind.success);
        Navigator.of(context).pop();
      }
    } catch (e) {
      if (!mounted) return;
      final message = e is AuraApiError && e.statusCode == 404
          ? l10n.chatExportNothing
          : e is AuraApiError && e.statusCode == 429
              ? l10n.chatExportTooSoon
              : AuraFailure.from(e).message;
      AuraSnackbar.show(context, message: message, kind: AuraSnackbarKind.error);
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final busy = _busy != null;
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.chatExportTitle, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AuraSpacing.xs),
            Text(l10n.chatExportPartialNote, style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: AuraSpacing.md),
            AuraButton(
              key: const Key('chat-export-markdown'),
              label: l10n.chatExportMarkdown,
              icon: Icons.article_outlined,
              expand: true,
              loading: _busy == ConversationExportFormat.markdown,
              onPressed: busy ? null : () => _export(ConversationExportFormat.markdown),
            ),
            const SizedBox(height: AuraSpacing.sm),
            AuraButton(
              key: const Key('chat-export-json'),
              label: l10n.chatExportJson,
              icon: Icons.data_object,
              variant: AuraButtonVariant.secondary,
              expand: true,
              loading: _busy == ConversationExportFormat.json,
              onPressed: busy ? null : () => _export(ConversationExportFormat.json),
            ),
          ],
        ),
      ),
    );
  }
}
