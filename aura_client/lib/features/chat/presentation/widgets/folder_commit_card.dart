import 'package:flutter/material.dart';

import 'package:aura_client/core/ai/commit_consent.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/l10n/l10n.dart';

/// "Commit and push?" for the person's own changes (ADR-092): every file, the message, which they can
/// reword, the branch and where it goes, with one button for each thing it can do.
class FolderCommitForm extends StatefulWidget {
  const FolderCommitForm({
    super.key,
    required this.commit,
    required this.onCommit,
    required this.onNotNow,
    this.toDefaultBranch = false,
    this.warnings = const [],
    this.notes = const [],
    this.showButtons = true,
  });

  final FolderCommit commit;

  /// With the message when the person changed it, and whether to push. Null while it cannot be approved.
  final void Function({String? message, required bool push})? onCommit;
  final VoidCallback? onNotNow;

  /// The push puts the change on the branch everyone works from.
  final bool toDefaultBranch;

  /// The server's own warnings about these files, as chips.
  final List<Widget> warnings;

  /// What the approval card says of any call: when it expires, why it cannot be approved.
  final List<Widget> notes;

  /// False where approving would be wasted; the notes say why.
  final bool showButtons;

  @override
  State<FolderCommitForm> createState() => _FolderCommitFormState();
}

class _FolderCommitFormState extends State<FolderCommitForm> {
  late final _message = TextEditingController(text: widget.commit.message);

  @override
  void didUpdateWidget(covariant FolderCommitForm old) {
    super.didUpdateWidget(old);
    if (old.commit != widget.commit) _message.text = widget.commit.message;
  }

  @override
  void dispose() {
    _message.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final commit = widget.commit;
    final hasFiles = commit.files.isNotEmpty;
    final words = _message.text.trim();
    final ready = widget.onCommit != null && (!hasFiles || words.isNotEmpty);

    void answer({required bool push}) =>
        widget.onCommit!(message: hasFiles && words != commit.message ? words : null, push: push);

    Widget caption(String label) => Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.md, bottom: AuraSpacing.xs),
          child: Text(label, style: text.labelMedium?.copyWith(color: palette.textSecondary)),
        );
    Widget fact(String label, String value) => Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.sm),
          // On one line where both fit, else the value goes under its label.
          child: Wrap(
            alignment: WrapAlignment.spaceBetween,
            spacing: AuraSpacing.md,
            children: [
              Text(label, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
              LtrContent(child: SelectableText(value, style: AuraTypography.code(palette, fontSize: 13))),
            ],
          ),
        );

    return Column(
      key: const Key('folder-commit-form'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          !commit.push
              ? l10n.folderCommitTitleCommit
              : hasFiles
                  ? l10n.folderCommitTitle
                  : l10n.folderCommitTitlePush,
          key: const Key('folder-commit-title'),
          style: text.titleMedium,
        ),
        if (hasFiles) ...[
          caption(l10n.folderCommitFiles(commit.files.length)),
          _FileList(files: commit.files),
          caption(l10n.folderCommitMessage),
          Directionality(
            textDirection: directionOfText(_message.text) ?? Directionality.of(context),
            child: AuraTextField(
              key: const Key('folder-commit-message'),
              controller: _message,
              // The server's limit (MAX_MESSAGE).
              maxLength: 2000,
              maxLines: 3,
              enabled: widget.onCommit != null,
              onChanged: (_) => setState(() {}),
            ),
          ),
        ],
        fact(l10n.folderCommitBranch, commit.branch),
        if (commit.push) fact(l10n.folderCommitGoesTo, commit.repo),
        if (commit.earlierCommits > 0) ...[
          const SizedBox(height: AuraSpacing.sm),
          Text(
            hasFiles ? l10n.folderCommitEarlier(commit.earlierCommits) : l10n.folderCommitOnlyEarlier(commit.earlierCommits),
            key: const Key('folder-commit-earlier'),
            style: text.bodySmall,
          ),
        ],
        if (commit.push && widget.toDefaultBranch) ...[
          const SizedBox(height: AuraSpacing.md),
          Row(
            key: const Key('folder-commit-default-branch'),
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(Icons.warning_amber_rounded, size: 18, color: palette.warning),
              const SizedBox(width: AuraSpacing.xs),
              Expanded(child: Text(l10n.folderCommitDefaultBranch(commit.branch), style: text.bodySmall)),
            ],
          ),
        ],
        if (widget.warnings.isNotEmpty) ...[
          const SizedBox(height: AuraSpacing.sm),
          Wrap(spacing: AuraSpacing.xs, runSpacing: AuraSpacing.xs, children: widget.warnings),
        ],
        for (final note in widget.notes) ...[const SizedBox(height: AuraSpacing.sm), note],
        const SizedBox(height: AuraSpacing.md),
        if (widget.showButtons) ...[
          AuraButton(
            key: const Key('folder-commit-yes'),
            label: !commit.push
                ? l10n.folderCommitButtonCommit
                : hasFiles
                    ? l10n.folderCommitButton
                    : l10n.folderCommitButtonPush,
            expand: true,
            onPressed: ready ? () => answer(push: commit.push) : null,
          ),
          const SizedBox(height: AuraSpacing.sm),
          if (commit.push && hasFiles) ...[
            AuraButton(
              key: const Key('folder-commit-only'),
              label: l10n.folderCommitButtonOnly,
              expand: true,
              variant: AuraButtonVariant.secondary,
              onPressed: ready ? () => answer(push: false) : null,
            ),
            const SizedBox(height: AuraSpacing.sm),
          ],
        ],
        AuraButton(
          key: const Key('folder-commit-not-now'),
          label: l10n.folderCommitNotNow,
          expand: true,
          variant: AuraButtonVariant.ghost,
          onPressed: widget.onNotNow,
        ),
      ],
    );
  }
}

/// Every file, none left out: a long list scrolls in its own box.
class _FileList extends StatefulWidget {
  const _FileList({required this.files});
  final List<String> files;

  @override
  State<_FileList> createState() => _FileListState();
}

class _FileListState extends State<_FileList> {
  static const _shown = 8;
  final _scroll = ScrollController();

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final names = LtrContent(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final file in widget.files)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 2),
              child: Text(file, style: AuraTypography.code(palette, fontSize: 13)),
            ),
        ],
      ),
    );
    return Container(
      key: const Key('folder-commit-files'),
      constraints: widget.files.length > _shown ? const BoxConstraints(maxHeight: 200) : null,
      padding: const EdgeInsets.all(AuraSpacing.sm),
      decoration: BoxDecoration(color: palette.surfaceVariant, borderRadius: BorderRadius.circular(AuraRadius.sm)),
      child: widget.files.length > _shown
          ? Scrollbar(
              controller: _scroll,
              thumbVisibility: true,
              child: SingleChildScrollView(controller: _scroll, child: names),
            )
          : names,
    );
  }
}
