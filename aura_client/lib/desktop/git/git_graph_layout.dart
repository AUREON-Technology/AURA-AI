/// Lane layout for the Git graph (branches, merges, tags).
///
/// Pure: commits in, one [GraphRow] per commit out, so the geometry is tested without a canvas.
/// Commits must arrive newest-first in topological order -- children before parents -- which is
/// what `git log --all --topo-order` prints. A parent that is not in the list (history cut off at
/// the limit) is drawn as a line leaving the bottom of the graph.
library;

import 'package:aura_client/desktop/state/desktop_application_state.dart';

/// One line of the graph, in lane indexes. Row-local: y runs from the row's top (0) through the
/// node (0.5) to its bottom (1).
class GraphRow {
  const GraphRow({
    required this.commit,
    required this.lane,
    required this.laneCount,
    required this.passing,
    required this.entering,
    required this.exiting,
  });

  final GitCommit commit;

  /// Lane of this commit's node.
  final int lane;

  /// Widest the graph is at this row (lanes used above, here or below).
  final int laneCount;

  /// Lanes whose line runs straight through this row, top to bottom.
  final List<int> passing;

  /// Lanes whose line arrives from above and ends at this node (the node's own lane is included
  /// unless this commit has no child in the list; further entries are branches merging in here).
  final List<int> entering;

  /// Lanes the node's lines leave towards, one per parent (first = same lane unless it was
  /// already taken by an older line).
  final List<int> exiting;

  bool get isMerge => commit.parents.length > 1;
}

List<GraphRow> layoutGitGraph(List<GitCommit> commits) {
  final lanes = <String?>[]; // lane -> sha the line is waiting for
  final rows = <GraphRow>[];

  int freeLane() {
    final free = lanes.indexOf(null);
    if (free != -1) return free;
    lanes.add(null);
    return lanes.length - 1;
  }

  for (final commit in commits) {
    final waiting = <int>[
      for (var i = 0; i < lanes.length; i++)
        if (lanes[i] == commit.sha) i,
    ];
    final lane = waiting.isNotEmpty ? waiting.first : freeLane();
    final widthAbove = lanes.length;
    final passing = <int>[
      for (var i = 0; i < lanes.length; i++)
        if (lanes[i] != null && i != lane && !waiting.contains(i)) i,
    ];
    for (final i in waiting) {
      lanes[i] = null;
    }

    final exiting = <int>[];
    for (var p = 0; p < commit.parents.length; p++) {
      final parent = commit.parents[p];
      final existing = lanes.indexOf(parent);
      if (existing != -1) {
        exiting.add(existing);
      } else if (p == 0) {
        lanes[lane] = parent;
        exiting.add(lane);
      } else {
        final target = freeLane();
        lanes[target] = parent;
        exiting.add(target);
      }
    }
    // Lanes that carry on past this row must be drawn in the bottom half too.
    final carried = <int>[
      for (final i in passing) i,
    ];
    rows.add(GraphRow(
      commit: commit,
      lane: lane,
      laneCount: [widthAbove, lanes.length, lane + 1, ...exiting.map((e) => e + 1)]
          .reduce((a, b) => a > b ? a : b),
      passing: carried,
      entering: waiting,
      exiting: exiting,
    ));
    while (lanes.isNotEmpty && lanes.last == null) {
      lanes.removeLast();
    }
  }
  return rows;
}

/// A decoration from `git log --format=%D`, ready to show as a chip.
enum GraphRefKind { head, branch, remote, tag }

class GraphRef {
  const GraphRef(this.kind, this.label);
  final GraphRefKind kind;
  final String label;
}

List<GraphRef> parseGraphRefs(List<String> refs) {
  final out = <GraphRef>[];
  for (final raw in refs) {
    final ref = raw.trim();
    if (ref.isEmpty) continue;
    if (ref.startsWith('tag: ')) {
      out.add(GraphRef(GraphRefKind.tag, ref.substring(5)));
    } else if (ref.startsWith('HEAD -> ')) {
      out.add(GraphRef(GraphRefKind.head, ref.substring(8)));
    } else if (ref == 'HEAD') {
      out.add(const GraphRef(GraphRefKind.head, 'HEAD'));
    } else if (ref.contains('/') && ref.split('/').first.isNotEmpty && _looksRemote(ref)) {
      out.add(GraphRef(GraphRefKind.remote, ref));
    } else {
      out.add(GraphRef(GraphRefKind.branch, ref));
    }
  }
  return out;
}

// `origin/main` is a remote ref; `feature/login` is a local branch. git prints both the same
// way, so only the usual remote names are treated as remotes.
bool _looksRemote(String ref) => const {'origin', 'upstream'}.contains(ref.split('/').first);
