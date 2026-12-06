/// The cloud sessions notice (ADR-072 decision 6): shown before the first cloud session, because the
/// *server* then runs and keeps the person's code.
///
/// **The wording is pending the owner's approval.** It is a legal and privacy text that ADR-072
/// deliberately does not supply, so [engineerCloudConsentBody] is a neutral placeholder and the
/// sheet never lets anyone agree to it: while the server says `notice_is_placeholder`, or requires
/// a version other than [kCloudConsentNoticeVersion], the sheet says so and offers no Agree.
/// To go live the owner supplies the wording, which replaces `engineerCloudConsentBody` (en and ar)
/// together with [kCloudConsentNoticeVersion] and the server's version and placeholder flag.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The version of the notice text this app carries. PENDING OWNER WORDING: it equals the server's
/// placeholder version (`CLOUD_CONSENT_NOTICE_VERSION`) on purpose, and agreement is refused while the server calls its notice a
/// placeholder, so this app cannot record consent to words nobody approved.
const kCloudConsentNoticeVersion = 'placeholder-0';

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
                Text(l10n.engineerCloudConsentBody, key: const ValueKey('cloud-consent-body')),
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
