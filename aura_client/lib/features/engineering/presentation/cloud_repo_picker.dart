/// Which GitHub repository a new cloud session is bound to (ADR-072 decision 1): the repositories
/// the person's own connected GitHub can reach (`/integrations/github/repos`).
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/engineering/data/github_integration_repository.dart';
import 'package:aura_client/features/engineering/presentation/github_connection_page.dart'
    show githubAuthorizeLauncherProvider;
import 'package:aura_client/l10n/l10n.dart';

class CloudRepoPicker extends ConsumerWidget {
  const CloudRepoPicker({super.key, required this.selected, required this.onSelected});

  final String? selected;
  final ValueChanged<String> onSelected;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final repos = ref.watch(githubRepositoriesProvider);

    Widget line(String text, {Key? key, List<Widget> actions = const []}) => Column(
          key: key,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(text, style: TextStyle(fontSize: 13, color: palette.textSecondary)),
            if (actions.isNotEmpty) Wrap(spacing: AuraSpacing.sm, children: actions),
          ],
        );

    final check = TextButton(
      key: const ValueKey('cloud-repo-recheck'),
      onPressed: () => ref.invalidate(githubRepositoriesProvider),
      child: Text(l10n.engineerCloudCheckAgain),
    );

    return repos.when(
      loading: () => const Padding(
        padding: EdgeInsets.all(AuraSpacing.md),
        child: Center(child: SizedBox.square(dimension: 20, child: CircularProgressIndicator(strokeWidth: 2))),
      ),
      error: (_, _) => line(l10n.engineerCloudRepoLoadFailed, key: const ValueKey('cloud-repo-error'), actions: [check]),
      data: (list) {
        // Null: no GitHub account is linked.
        if (list == null) {
          return line(
            l10n.engineerCloudRepoNotConnected,
            key: const ValueKey('cloud-repo-not-connected'),
            actions: [
              TextButton(
                key: const ValueKey('cloud-repo-connect'),
                onPressed: () => ref.read(githubAuthorizeLauncherProvider)(),
                child: Text(l10n.engineerCloudConnectGithub),
              ),
              check,
            ],
          );
        }
        if (list.isEmpty) {
          return line(l10n.engineerCloudRepoEmpty, key: const ValueKey('cloud-repo-empty'), actions: [check]);
        }
        return ConstrainedBox(
          constraints: const BoxConstraints(maxHeight: 220),
          child: ListView(
            key: const ValueKey('cloud-repo-list'),
            shrinkWrap: true,
            children: [
              for (final repo in list)
                Semantics(
                  selected: repo.fullName == selected,
                  child: ListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    onTap: () => onSelected(repo.fullName),
                    leading: Icon(
                      repo.fullName == selected ? Icons.radio_button_checked : Icons.radio_button_unchecked,
                      color: repo.fullName == selected ? palette.brand : palette.textSecondary,
                      size: 20,
                    ),
                    // `owner/name` reads left to right whatever the app language.
                    title: Text(repo.fullName, textDirection: TextDirection.ltr),
                    trailing: repo.private ? const Icon(Icons.lock_outline, size: 16) : null,
                  ),
                ),
            ],
          ),
        );
      },
    );
  }
}
