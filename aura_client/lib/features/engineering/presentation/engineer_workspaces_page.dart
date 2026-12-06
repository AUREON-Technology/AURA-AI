import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/engineer/engineer_workspaces.dart';
import 'package:aura_client/core/ai/engineer/workspaces_panel.dart';
import 'package:aura_client/core/design_system/components/aura_refresh_action.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

/// "Cloud workspaces": the Engineer's persistent server-side checkouts (ADR-013). A workspace is
/// server-side state with a deadline, so it needs a place the person can always get back to.
class EngineerWorkspacesPage extends ConsumerWidget {
  const EngineerWorkspacesPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: palette.background,
        title: Text(context.l10n.engineerCloudWorkspacesTitle),
        actions: [AuraRefreshAction(onRefresh: () => ref.refresh(engineerWorkspacesProvider.future))],
      ),
      body: RefreshIndicator(
        // A failed reload shows in the panel itself, which offers its own retry.
        onRefresh: () => ref.refresh(engineerWorkspacesProvider.future).then<void>((_) {}, onError: (_) {}),
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.all(AuraSpacing.md),
          children: const [EngineerWorkspacesPanel()],
        ),
      ),
    );
  }
}
