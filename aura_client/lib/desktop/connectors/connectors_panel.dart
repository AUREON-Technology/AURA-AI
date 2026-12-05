/// Connectors: what the IDE's Engineer can reach -- this computer's daemon and GitHub.
///
/// Read-only in this slice: it reports real status from `GET /host/folders` and
/// `GET /integrations/github/status`. Connecting still happens in the existing flows.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/engineering/data/github_integration_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

class ConnectorsPanel extends ConsumerWidget {
  const ConnectorsPanel({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final host = ref.watch(hostFoldersProvider);
    final github = ref.watch(githubConnectionStatusProvider);
    return Container(
      color: palette.surface,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.xs, AuraSpacing.xs),
            child: Row(children: [
              Expanded(
                child: Text(l10n.ideConnectorsTitle.toUpperCase(),
                    style: TextStyle(color: palette.textSecondary, fontSize: 11, fontWeight: FontWeight.w600)),
              ),
              IconButton(
                tooltip: l10n.ideConnectorsRefresh,
                icon: const Icon(Icons.refresh, size: 16),
                onPressed: () {
                  ref.invalidate(hostFoldersProvider);
                  ref.invalidate(githubConnectionStatusProvider);
                },
              ),
            ]),
          ),
          _row(
            palette,
            icon: Icons.computer,
            title: l10n.ideConnectorsComputer,
            status: host.when(
              loading: () => (l10n.ideConnectorsChecking, null),
              error: (_, _) => (l10n.ideConnectorsUnknown, false),
              data: (h) => (h.connected ? l10n.ideConnectorsConnected : l10n.ideConnectorsNotConnected, h.connected),
            ),
          ),
          _row(
            palette,
            icon: Icons.code,
            title: l10n.ideConnectorsGithub,
            status: github.when(
              loading: () => (l10n.ideConnectorsChecking, null),
              error: (_, _) => (l10n.ideConnectorsUnknown, false),
              data: (g) => (
                g.connected
                    ? (g.githubLogin == null ? l10n.ideConnectorsConnected : l10n.ideConnectorsGithubAs(g.githubLogin!))
                    : l10n.ideConnectorsNotConnected,
                g.connected,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _row(AuraPalette palette, {required IconData icon, required String title, required (String, bool?) status}) {
    final (text, ok) = status;
    final color = ok == null ? palette.textDisabled : (ok ? palette.success : palette.textSecondary);
    return ListTile(
      dense: true,
      leading: Icon(icon, size: 18, color: palette.textSecondary),
      title: Text(title, style: TextStyle(color: palette.textPrimary, fontSize: 13)),
      subtitle: Text(text, style: TextStyle(color: color, fontSize: 11)),
      trailing: Icon(Icons.circle, size: 9, color: color),
    );
  }
}
