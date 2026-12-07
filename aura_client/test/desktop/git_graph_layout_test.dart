import 'package:aura_client/desktop/git/git_graph_layout.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:flutter_test/flutter_test.dart';

GitCommit c(String sha, [List<String> parents = const [], List<String> refs = const []]) =>
    GitCommit(sha: sha, author: 'a', date: 'd', subject: sha, parents: parents, refs: refs);

void main() {
  test('a straight history stays in lane 0', () {
    final rows = layoutGitGraph([c('c', ['b']), c('b', ['a']), c('a')]);
    expect(rows.map((r) => r.lane), [0, 0, 0]);
    expect(rows.first.entering, isEmpty); // nothing above the newest commit
    expect(rows[1].entering, [0]);
    expect(rows.last.exiting, isEmpty); // root
  });

  test('a branch and its merge use a second lane and rejoin', () {
    // m merges f (feature) into main; both descend from base.
    final rows = layoutGitGraph([
      c('m', ['b2', 'f']),
      c('f', ['base']),
      c('b2', ['base']),
      c('base'),
    ]);
    expect(rows[0].isMerge, isTrue);
    expect(rows[0].exiting, [0, 1]); // first parent stays, second opens lane 1
    expect(rows[1].lane, 1); // f sits on the feature lane
    expect(rows[1].passing, [0]); // main's line runs past it
    expect(rows[2].lane, 0);
    expect(rows[2].exiting, [1]); // b2 joins the line already waiting for base, in lane 1
    expect(rows[3].lane, 1); // so base is drawn on that lane
    expect(rows[3].entering, [1]);
    expect(rows[3].laneCount, 2);
  });

  test('two lines waiting for the same parent share one lane afterwards', () {
    final rows = layoutGitGraph([c('x', ['p']), c('y', ['p']), c('p')]);
    expect(rows[0].exiting, [0]);
    expect(rows[1].lane, 1);
    expect(rows[1].exiting, [0]); // joins the existing line, no third lane
    expect(rows[2].entering, [0]); // y's line already curved into lane 0 on its own row
  });

  test('a parent cut off by the limit is a line leaving the bottom', () {
    final rows = layoutGitGraph([c('b', ['a'])]);
    expect(rows.single.exiting, [0]);
  });

  test('refs are classified for the chips', () {
    final refs = parseGraphRefs(['HEAD -> main', 'origin/main', 'tag: v1.0', 'feature/login']);
    expect(refs.map((r) => r.kind), [GraphRefKind.head, GraphRefKind.remote, GraphRefKind.tag, GraphRefKind.branch]);
    expect(refs[0].label, 'main');
    expect(refs[2].label, 'v1.0');
  });
}
