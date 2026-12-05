// The "Changes" view of one recorded file change: its path, `+A −R` and a unified diff, with copy.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/features/chat/presentation/widgets/sandbox_diff_view.dart';
import 'package:aura_client/features/engineering/data/engineer_run_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

/// `+9 −2`, or `+9` alone when the server could not tell how many lines went (unknown is not zero).
String changeCounts(BuildContext context, EngineerRun run) {
  final added = run.linesAdded;
  if (added == null) return '';
  final removed = run.linesRemoved;
  return removed == null
      ? context.l10n.engineerChangeCountsUnknown(added)
      : context.l10n.engineerChangeCounts(added, removed);
}

/// Whether the server refused to show this file because it holds secrets.
bool isSecretFileRefusal(Object error) =>
    error is AuraApiError && error.statusCode == 403 && error.details['reason'] == 'secret_file';

class EngineerChangesView extends ConsumerWidget {
  const EngineerChangesView({super.key, required this.run});

  final EngineerRun run;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final async = ref.watch(engineerRunDiffProvider(run.id));
    return Column(
      key: const Key('engineer-changes'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(l10n.engineerChangesTitle, style: Theme.of(context).textTheme.bodySmall?.copyWith(fontWeight: FontWeight.w600)),
            ),
            Text(changeCounts(context, run), key: const Key('change-counts'), style: AuraTypography.code(palette, color: palette.textSecondary)),
            if (async.hasValue)
              IconButton(
                key: const Key('copy-diff'),
                tooltip: l10n.engineerChangesCopy,
                icon: Icon(Icons.copy, size: 18, color: palette.textSecondary),
                onPressed: () => Clipboard.setData(ClipboardData(text: async.requireValue.diff)),
              ),
          ],
        ),
        async.when(
          loading: () => const Padding(padding: EdgeInsets.all(AuraSpacing.md), child: LinearProgressIndicator()),
          error: (e, _) => isSecretFileRefusal(e)
              ? Text(l10n.engineerChangesSecret, key: const Key('changes-secret'), style: TextStyle(color: palette.textSecondary))
              : AuraFailureView(
                  failure: AuraFailure.from(e),
                  compact: true,
                  onRetry: () => ref.invalidate(engineerRunDiffProvider(run.id)),
                ),
          data: (diff) => diff.diff.trim().isEmpty
              ? Text(l10n.engineerChangesNone, key: const Key('changes-none'))
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    SandboxDiffView(diffText: diff.diff),
                    const SizedBox(height: AuraSpacing.xs),
                    if (diff.truncated)
                      Text(l10n.engineerChangesCut, key: const Key('changes-cut'), style: TextStyle(fontSize: 12, color: palette.warning)),
                    Text(l10n.engineerChangesBasis, style: TextStyle(fontSize: 12, color: palette.textSecondary)),
                  ],
                ),
        ),
      ],
    );
  }
}
