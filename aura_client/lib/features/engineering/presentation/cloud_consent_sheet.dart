/// The cloud sessions notice (ADR-072 decision 6): shown before the first cloud session, because the
/// *server* then runs and keeps the person's code.
///
/// The app carries the text ([cloudConsentPoints]) for one version, [kCloudConsentNoticeVersion]. While
/// the server requires another version, or says it has no approved wording (`notice_is_placeholder`),
/// the sheet says so and offers no Agree: nobody can agree to words they were not shown. Changing the
/// text means changing it in both languages with this version and the server's
/// `CLOUD_CONSENT_NOTICE_VERSION` in the same commit, and everyone is asked again.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The version of the notice text this app carries: the server's `CLOUD_CONSENT_NOTICE_VERSION`.
const kCloudConsentNoticeVersion = '2026-12-28';

/// The notice, one point to a line.
List<String> cloudConsentPoints(AppLocalizations l10n) => [
      l10n.engineerCloudConsentPointWhere,
      l10n.engineerCloudConsentPointCopy,
      l10n.engineerCloudConsentPointRead,
      l10n.engineerCloudConsentPointModels,
      l10n.engineerCloudConsentPointKept,
      l10n.engineerCloudConsentPointWithdraw,
    ];

/// Shows the notice; true when the person agreed and the server recorded it.
Future<bool> showCloudConsentSheet(BuildContext context) async {
  final agreed = await showModalBottomSheet<bool>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    useSafeArea: true,
    builder: (_) => const CloudConsentSheet(),
  );
  return agreed == true;
}

class CloudConsentSheet extends ConsumerStatefulWidget {
  const CloudConsentSheet({super.key});

  @override
  ConsumerState<CloudConsentSheet> createState() => _CloudConsentSheetState();
}

class _CloudConsentSheetState extends ConsumerState<CloudConsentSheet> {
  late Future<CloudConsent> _consent = ref.read(cloudConsentClientProvider).fetch();
  bool _saving = false;
  String? _error;

  Future<void> _agree(CloudConsent consent) async {
    final l10n = context.l10n;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await ref.read(cloudConsentClientProvider).accept(kCloudConsentNoticeVersion);
      // Settings shows the way to withdraw from now on.
      ref.invalidate(cloudConsentProvider);
      if (mounted) Navigator.of(context).pop(true);
    } on CloudConsentVersionMismatch {
      if (mounted) setState(() => _consent = ref.read(cloudConsentClientProvider).fetch());
    } catch (_) {
      if (mounted) setState(() => _error = l10n.engineerCloudConsentFailed);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
        child: FutureBuilder<CloudConsent>(
          future: _consent,
          builder: (context, snapshot) {
            final consent = snapshot.data;
            final String? blocked = snapshot.hasError
                ? l10n.engineerCloudConsentFailed
                : consent == null
                    ? null
                    : consent.noticeIsPlaceholder
                        ? l10n.engineerCloudConsentPending
                        : consent.currentVersion != kCloudConsentNoticeVersion
                            ? l10n.engineerCloudConsentUpdate
                            : null;
            final canAgree = consent != null && blocked == null && !_saving;
            return Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(l10n.engineerCloudConsentTitle, style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: AuraSpacing.md),
                Column(
                  key: const ValueKey('cloud-consent-body'),
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    for (final point in cloudConsentPoints(l10n))
                      Padding(
                        padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const ExcludeSemantics(
                              child: Padding(
                                padding: EdgeInsets.only(top: 7),
                                child: Icon(Icons.circle, size: 6),
                              ),
                            ),
                            const SizedBox(width: AuraSpacing.sm),
                            Expanded(child: Text(point)),
                          ],
                        ),
                      ),
                  ],
                ),
                if (blocked != null) ...[
                  const SizedBox(height: AuraSpacing.md),
                  Text(blocked, key: const ValueKey('cloud-consent-blocked')),
                ],
                if (_error != null) ...[
                  const SizedBox(height: AuraSpacing.md),
                  Text(_error!, key: const ValueKey('cloud-consent-error')),
                ],
                const SizedBox(height: AuraSpacing.lg),
                AuraButton(
                  key: const ValueKey('cloud-consent-agree'),
                  label: l10n.engineerCloudConsentAgree,
                  onPressed: canAgree ? () => _agree(consent) : null,
                ),
                TextButton(
                  key: const ValueKey('cloud-consent-not-now'),
                  onPressed: () => Navigator.of(context).pop(false),
                  child: Text(l10n.engineerCloudConsentNotNow),
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}
