/// One row of the Git graph: the lane lines, the commit node and the ref chips.
library;

import 'package:flutter/material.dart';
import 'package:aura_client/desktop/git/git_graph_layout.dart';
import 'package:aura_client/l10n/l10n.dart';

const double kGitGraphRowHeight = 44;
const double _laneWidth = 14;

/// Distinct without leaning on the app brand: the IDE look is neutral grey plus blue.
const List<Color> kGitGraphLaneColors = [
  Color(0xFF3170DC),
  Color(0xFF4EC9B0),
  Color(0xFFD7BA7D),
  Color(0xFFC586C0),
  Color(0xFFCE9178),
  Color(0xFF9CDCFE),
];

Color gitLaneColor(int lane) => kGitGraphLaneColors[lane % kGitGraphLaneColors.length];

double gitGraphWidth(int laneCount) => (laneCount < 1 ? 1 : laneCount) * _laneWidth + 4;

class GitGraphGutter extends StatelessWidget {
  const GitGraphGutter({super.key, required this.row, required this.maxLanes});

  final GraphRow row;

  /// Widest row of the whole graph, so every gutter is the same width and the text lines up.
  final int maxLanes;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    // The lines and colours say which branch this commit is on; a screen reader hears the lane
    // number instead, and whether the commit merges.
    final label = row.isMerge
        ? l10n.gitGraphLaneMerge(row.lane + 1, row.laneCount)
        : l10n.gitGraphLane(row.lane + 1, row.laneCount);
    return Semantics(
      label: label,
      image: true,
      child: SizedBox(
        width: gitGraphWidth(maxLanes),
        height: kGitGraphRowHeight,
        child: CustomPaint(painter: _GraphPainter(row, Theme.of(context).colorScheme.surface)),
      ),
    );
  }
}

class _GraphPainter extends CustomPainter {
  _GraphPainter(this.row, this.nodeRing);

  final GraphRow row;
  final Color nodeRing;

  double _x(int lane) => 2 + lane * _laneWidth + _laneWidth / 2;

  @override
  void paint(Canvas canvas, Size size) {
    final mid = size.height / 2;
    Paint line(int lane) => Paint()
      ..color = gitLaneColor(lane)
      ..strokeWidth = 1.6
      ..style = PaintingStyle.stroke;

    for (final lane in row.passing) {
      canvas.drawLine(Offset(_x(lane), 0), Offset(_x(lane), size.height), line(lane));
    }
    for (final lane in row.entering) {
      _curve(canvas, Offset(_x(lane), 0), Offset(_x(row.lane), mid), line(lane));
    }
    for (final target in row.exiting) {
      _curve(canvas, Offset(_x(row.lane), mid), Offset(_x(target), size.height), line(target));
    }
    final center = Offset(_x(row.lane), mid);
    canvas.drawCircle(center, 5, Paint()..color = nodeRing);
    canvas.drawCircle(center, row.isMerge ? 3.2 : 4, Paint()..color = gitLaneColor(row.lane));
  }

  void _curve(Canvas canvas, Offset from, Offset to, Paint paint) {
    if (from.dx == to.dx) {
      canvas.drawLine(from, to, paint);
      return;
    }
    final midY = (from.dy + to.dy) / 2;
    canvas.drawPath(
      Path()
        ..moveTo(from.dx, from.dy)
        ..cubicTo(from.dx, midY, to.dx, midY, to.dx, to.dy),
      paint,
    );
  }

  @override
  bool shouldRepaint(_GraphPainter old) => old.row != row || old.nodeRing != nodeRing;
}

class GitRefChip extends StatelessWidget {
  const GitRefChip({super.key, required this.ref});

  final GraphRef ref;

  @override
  Widget build(BuildContext context) {
    final (color, icon) = switch (ref.kind) {
      GraphRefKind.head => (const Color(0xFF3170DC), Icons.radio_button_checked),
      GraphRefKind.branch => (const Color(0xFF4EC9B0), Icons.call_split),
      GraphRefKind.remote => (const Color(0xFF9CDCFE), Icons.cloud_outlined),
      GraphRefKind.tag => (const Color(0xFFD7BA7D), Icons.sell_outlined),
    };
    return Container(
      margin: const EdgeInsetsDirectional.only(end: 4),
      padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 1),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.16),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: color.withValues(alpha: 0.5), width: 0.5),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 9, color: color),
          const SizedBox(width: 3),
          Text(ref.label, style: TextStyle(fontSize: 10, color: color, fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }
}
