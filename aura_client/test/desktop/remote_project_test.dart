import 'dart:io';

import 'package:aura_client/desktop/remote/remote_project.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;

void main() {
  test('the project id is stable, spelling-insensitive and does not contain the path', () {
    final a = remoteProjectId(r'C:\Work\aura-ai\');
    expect(a, remoteProjectId('c:/work/aura-ai'));
    expect(a, matches(RegExp(r'^p[0-9a-f]{16}$')));
    expect(a, isNot(contains('work')));
    expect(a, isNot(remoteProjectId('c:/work/other')));
  });

  test('the name is the last folder', () {
    expect(remoteProjectName(r'C:\Work\aura-ai\'), 'aura-ai');
    expect(remoteProjectName('/home/a/b'), 'b');
  });

  test('counts files, skipping VCS and build directories', () async {
    final dir = Directory.systemTemp.createTempSync('count_');
    addTearDown(() => dir.deleteSync(recursive: true));
    for (final f in ['a.txt', 'src/b.dart', 'src/deep/c.dart', '.git/x', 'node_modules/y/z.js', 'build/o.bin']) {
      File(p.join(dir.path, f)).createSync(recursive: true);
    }
    expect(await countProjectFiles(dir.path), 3);
  });

  test('a large folder reports the cap, and a missing one reports null', () async {
    final dir = Directory.systemTemp.createTempSync('count_');
    addTearDown(() => dir.deleteSync(recursive: true));
    for (var i = 0; i < 30; i++) {
      File(p.join(dir.path, 'f$i')).createSync();
    }
    expect(await countProjectFiles(dir.path, cap: 10), 10);
    expect(await countProjectFiles(p.join(dir.path, 'nope')), isNull);
  });
}
