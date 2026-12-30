import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart' show agentsProvider;
import 'package:aura_client/features/chat/presentation/widgets/chat_panel.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/cloud_execution.dart';
import '../data/cloud_sessions_repository.dart' show cloudExecutionProvider;
import '../data/code_start.dart';
import '../data/computer_status.dart';
import 'cloud_consent_sheet.dart';
import 'cloud_refusal.dart';
import 'cloud_repo_picker.dart';

/// Where work goes, as the sheet hands it back: the place, and the folder on the computer.
typedef CodePlacePick = ({CodePlace place, String? folder});

/// The last part of a folder's path: "shop" for `E:\work\shop`.
String folderName(String path) {
  final parts = path.split(RegExp(r'[\\/]+')).where((p) => p.isNotEmpty).toList();
  return parts.isEmpty ? path : parts.last;
}

/// "Where should it work?": GitHub, the person's computer with the one step that is left before it
/// can be used, and AURA's cloud. With [planFirst] it also holds "Show me the plan first", which
/// [onPlanFirst] saves as it is switched. Without [cloud] the cloud is left out: an open session
/// cannot be moved there. Null when closed without a pick.
Future<CodePlacePick?> showCodePlaceSheet(
  BuildContext context, {
  required CodePlace? place,
  String? folder,
  bool cloud = true,
  bool? planFirst,
  ValueChanged<bool>? onPlanFirst,
}) =>
    showChatPanel<CodePlacePick>(
      context,
      panelKey: const ValueKey('code-place-panel'),
      builder: (_) => CodePlaceSheet(
        place: place,
        folder: folder,
        cloud: cloud,
        planFirst: planFirst,
        onPlanFirst: onPlanFirst,
      ),
    );

class CodePlaceSheet extends ConsumerStatefulWidget {
  const CodePlaceSheet({
    super.key,
    required this.place,
    this.folder,
    this.cloud = true,
    this.planFirst,
    this.onPlanFirst,
  });

  final CodePlace? place;
  final String? folder;
  final bool cloud;
  final bool? planFirst;
  final ValueChanged<bool>? onPlanFirst;

  @override
  ConsumerState<CodePlaceSheet> createState() => _CodePlaceSheetState();
}

class _CodePlaceSheetState extends ConsumerState<CodePlaceSheet> {
  late bool _plan = widget.planFirst ?? false;

  /// The computer was tapped while it is not ready: its missing step shows.
  late bool _showStep = widget.place == CodePlace.computer;

  @override
  void initState() {
    super.initState();
    // The page under this sheet keeps the last answer; what matters is the computer now.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) recheckComputer(ref);
    });
  }

  void _pick(CodePlace place, {String? folder}) => Navigator.of(context).pop((place: place, folder: folder));

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final check = watchComputer(ref);
    return SafeArea(
      child: SingleChildScrollView(
        key: const ValueKey('code-place-sheet'),
        padding: const EdgeInsets.only(bottom: AuraSpacing.md),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.sm),
              child: Text(l10n.codePlaceTitle, style: Theme.of(context).textTheme.titleMedium),
            ),
            _row(
              CodePlace.github,
              icon: Icons.account_tree_outlined,
              title: l10n.codePlaceGithub,
              note: l10n.codePlaceGithubHint,
              onTap: () => _pick(CodePlace.github),
            ),
            ..._computer(l10n, check),
            if (widget.cloud) ..._cloud(l10n, ref.watch(cloudExecutionProvider)),
            if (widget.planFirst != null)
              AuraListTile(
                key: const ValueKey('code-plan-first'),
                icon: Icons.checklist,
                title: l10n.codePlanFirst,
                subtitle: l10n.codePlanFirstHint,
                trailing: Switch(value: _plan, onChanged: _setPlan),
                onTap: () => _setPlan(!_plan),
              ),
          ],
        ),
      ),
    );
  }

  void _setPlan(bool on) {
    setState(() => _plan = on);
    widget.onPlanFirst?.call(on);
  }

  Widget _row(
    CodePlace place, {
    required IconData icon,
    required String title,
    required String note,
    required VoidCallback? onTap,
    Widget? action,
  }) {
    final chosen = widget.place == place;
    final palette = AuraPalette.of(context);
    return AuraListTile(
      key: ValueKey('code-place-${place.wire}'),
      icon: icon,
      iconColor: onTap == null ? palette.textSecondary : null,
      title: title,
      subtitle: note,
      selected: chosen,
      // No arrow: a row is a choice, not a way to another page.
      trailing: action ?? (chosen ? Icon(Icons.check, color: palette.brandOnSurfaceText) : const SizedBox.shrink()),
      onTap: onTap,
    );
  }

  List<Widget> _computer(AppLocalizations l10n, ComputerCheck check) {
    final palette = AuraPalette.of(context);
    final state = check.state;
    final roots = check.ready ? check.folders!.roots : const <HostFolder>[];
    final missing = check.failed || (state != null && !check.ready);
    return [
      _row(
        CodePlace.computer,
        icon: Icons.computer_outlined,
        title: check.name ?? l10n.engineerComputerUnnamed,
        note: check.failed
            ? l10n.engineerDesktopCheckFailed
            : state == null
                ? l10n.engineerComputerChecking
                : computerStateLabel(l10n, state),
        action: missing && !_showStep
            ? TextButton(
                key: const ValueKey('code-place-set-up'),
                onPressed: () => setState(() => _showStep = true),
                child: Text(l10n.codePlaceSetUp),
              )
            : null,
        onTap: roots.length == 1
            ? () => _pick(CodePlace.computer, folder: roots.single.path)
            : missing
                ? () => setState(() => _showStep = true)
                : null,
      ),
      if (missing && _showStep) _missingStep(l10n, check),
      // More than one shared folder: the folder is the pick.
      if (roots.length > 1)
        for (final root in roots)
          Semantics(
            selected: root.path == widget.folder,
            child: ListTile(
              key: ValueKey('code-place-folder-${root.path}'),
              dense: true,
              contentPadding: const EdgeInsetsDirectional.only(start: 64, end: AuraSpacing.lg),
              // A path reads left to right whatever the app language.
              title: Text(
                root.path,
                textDirection: TextDirection.ltr,
                textAlign: Directionality.of(context) == TextDirection.rtl ? TextAlign.right : TextAlign.left,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
              trailing: widget.place == CodePlace.computer && root.path == widget.folder
                  ? Icon(Icons.check, size: 20, color: palette.brandOnSurfaceText)
                  : null,
              onTap: () => _pick(CodePlace.computer, folder: root.path),
            ),
          ),
    ];
  }

  /// The one step that is left before AURA can work on the computer, and a way to look again.
  Widget _missingStep(AppLocalizations l10n, ComputerCheck check) {
    final palette = AuraPalette.of(context);
    final state = check.state;
    final step = state == null ? null : computerNextStep(l10n, state);
    final checking = ref.watch(hostFoldersProvider).isLoading;
    return Container(
      key: const ValueKey('code-place-computer-step'),
      margin: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.sm),
      padding: const EdgeInsets.fromLTRB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.md, 0),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.md),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (step != null) Text(step, style: TextStyle(fontSize: 13, color: palette.textPrimary)),
          Wrap(children: [
            if (state == ComputerState.nonePaired)
              TextButton(
                key: const ValueKey('code-place-pair'),
                onPressed: () => context.push('/engineer-remote-control'),
                child: Text(l10n.engineerComputerPairOffer),
              ),
            TextButton(
              key: const ValueKey('code-place-check-again'),
              onPressed: checking ? null : () => recheckComputer(ref),
              child: Text(l10n.engineerDesktopRefresh),
            ),
          ]),
        ],
      ),
    );
  }

  /// The cloud, driven by what the server says it will accept (`GET /agents` `execution`, ADR-072
  /// decision 7), with the reason in words whenever it would refuse.
  List<Widget> _cloud(AppLocalizations l10n, CloudExecution cloud) {
    Widget row(String note, {VoidCallback? onTap, Widget? action}) => _row(
          CodePlace.cloud,
          icon: Icons.cloud_outlined,
          title: l10n.codePlaceAuraCloud,
          note: note,
          onTap: onTap,
          action: action,
        );
    if (cloud.cloudAvailable) return [row(l10n.codePlaceCloudHint, onTap: () => _pick(CodePlace.cloud))];
    // Not open to this person yet, or a server that has never heard of it.
    if (!cloud.known || cloud.reason == 'cloud_unavailable') return [row(l10n.codePlaceCloudSoon)];
    final reason = cloudRefusalText(l10n, cloud.reason);
    return [
      switch (cloud.reason) {
        // The person can act on these: connect GitHub, or read and accept the notice.
        'github_not_connected' => row(
            reason,
            action: TextButton(
              key: const ValueKey('cloud-connect-github'),
              onPressed: () async {
                await context.push('/github-connect');
                // The server decides again whether the cloud is open now.
                if (mounted) ref.invalidate(agentsProvider);
              },
              child: Text(l10n.codePlaceSetUp),
            ),
          ),
        'cloud_consent_required' => row(reason, onTap: () async {
            final agreed = await showCloudConsentSheet(context);
            if (!agreed || !mounted) return;
            ref.invalidate(agentsProvider);
            _pick(CodePlace.cloud);
          }),
        _ => row(reason),
      },
    ];
  }
}

/// The repositories the person's own GitHub can reach, with Connect GitHub when none is linked.
/// Null when closed without a pick.
Future<String?> showCodeRepoSheet(BuildContext context, {String? selected}) => showChatPanel<String>(
      context,
      panelKey: const ValueKey('code-repo-panel'),
      builder: (sheet) => SafeArea(
        child: Padding(
          key: const ValueKey('code-repo-sheet'),
          padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(sheet.l10n.chatRepoSheetTitle, style: Theme.of(sheet).textTheme.titleMedium),
              const SizedBox(height: AuraSpacing.sm),
              CloudRepoPicker(selected: selected, onSelected: (repo) => Navigator.of(sheet).pop(repo)),
            ],
          ),
        ),
      ),
    );

/// A small button of a message box that says one choice and opens where it is made. A repository or
/// a folder name reads left to right in an Arabic app too ([latin]).
class CodeChoicePill extends StatelessWidget {
  const CodeChoicePill({
    super.key,
    required this.label,
    required this.onPressed,
    this.icon,
    this.latin = false,
    this.warn = false,
    this.tooltip,
  });

  final String label;
  final IconData? icon;
  final bool latin;

  /// The choice cannot be used now: a warning mark stands before it, and the sheet says why.
  final bool warn;
  final String? tooltip;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final color = onPressed == null ? palette.textDisabled : palette.textPrimary;
    return Tooltip(
      message: tooltip ?? label,
      child: InkWell(
        onTap: onPressed,
        borderRadius: BorderRadius.circular(AuraRadius.lg),
        // The drawn pill is small; what can be tapped is a full 44.
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 6),
          child: Container(
            constraints: const BoxConstraints(minHeight: 32),
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm),
            decoration: BoxDecoration(
              border: Border.all(color: palette.border),
              borderRadius: BorderRadius.circular(AuraRadius.lg),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (warn)
                  Icon(Icons.error_outline, size: 16, color: palette.warning)
                else if (icon != null)
                  Icon(icon, size: 16, color: palette.textSecondary),
                if (warn || icon != null) const SizedBox(width: 4),
                Flexible(
                  child: Text(
                    label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    textDirection: latin ? TextDirection.ltr : null,
                    style: Theme.of(context).textTheme.labelMedium?.copyWith(color: color),
                  ),
                ),
                Icon(Icons.arrow_drop_down, size: 18, color: palette.textSecondary),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// How the place of a piece of work reads on a pill: the computer's folder, or the place's name.
(IconData, String, bool latin) codePlaceLook(AppLocalizations l10n, CodePlace place, {String? folder}) => switch (place) {
      CodePlace.github => (Icons.account_tree_outlined, l10n.codePlaceGithub, true),
      CodePlace.computer => (
          Icons.computer_outlined,
          folder == null ? l10n.engineerComputerUnnamed : folderName(folder),
          folder != null,
        ),
      CodePlace.cloud => (Icons.cloud_outlined, l10n.codePlaceCloud, false),
    };

