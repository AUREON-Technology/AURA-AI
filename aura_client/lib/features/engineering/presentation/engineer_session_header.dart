// The session page's centred AppBar title (the navy design): the session's name, and under it
// "● status · project" in the status colour. The word carries the status; the dot only repeats it.
import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';

class EngineerSessionTitle extends StatelessWidget {
  const EngineerSessionTitle({
    super.key,
    required this.title,
    this.status,
    this.statusColor,
    this.project,
    this.statusKey,
    this.titleDirection,
  });

  final String title;

  /// The status in words; with no status the subtitle shows only [project].
  final String? status;
  final Color? statusColor;

  /// The project or repository the session works in, where known.
  final String? project;

  /// The key the status word carries, for tests that find it.
  final Key? statusKey;

  /// A repository name reads left to right whatever the app language; null follows the app.
  final TextDirection? titleDirection;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final color = statusColor ?? palette.textSecondary;
    final small = text.labelMedium?.copyWith(color: color, fontWeight: FontWeight.w500);
    final hasProject = project != null && project!.trim().isNotEmpty;
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          title,
          key: const Key('engineer-session-title'),
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          textAlign: TextAlign.center,
          textDirection: titleDirection,
          style: text.titleMedium,
        ),
        if (status != null || hasProject)
          Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (status != null) ...[
                ExcludeSemantics(
                  child: Container(
                    width: 8,
                    height: 8,
                    decoration: BoxDecoration(color: color, shape: BoxShape.circle),
                  ),
                ),
                const SizedBox(width: 6),
                Flexible(
                  child: Text(status!, key: statusKey, maxLines: 1, overflow: TextOverflow.ellipsis, style: small),
                ),
              ],
              if (hasProject)
                Flexible(
                  child: Text(
                    status != null ? ' · ${project!}' : project!,
                    key: const Key('engineer-session-project'),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: small,
                  ),
                ),
            ],
          ),
      ],
    );
  }
}
