import 'dart:convert';
import 'dart:io';

import 'package:aura_hostd/src/containment.dart';
import 'package:path/path.dart' as p;
import 'package:test/test.dart';

void main() {
  late Directory tempDir;
  late Directory workspaceDir;

  setUp(() {
    tempDir = Directory.systemTemp.createTempSync('aura_hostd_containment_test_');
    workspaceDir = Directory(p.join(tempDir.path, 'workspace'))..createSync();
  });

  tearDown(() {
    tempDir.deleteSync(recursive: true);
  });

  // ENG-D07 (audit 2026-12-08): credential folders and the daemon's own config are protected as
  // whole trees, not exact paths. The tests point the protected list at folders under a temp dir
  // so they never depend on the real home directory.
  group('protected trees (credential folders, the daemon config)', () {
    late Directory fakeHome;
    late Directory ssh;
    late Directory daemonConfig;
    late WorkspaceRoots roots;

    setUp(() {
      fakeHome = Directory(p.join(tempDir.path, 'home'))..createSync();
      ssh = Directory(p.join(fakeHome.path, '.ssh'))..createSync();
      File(p.join(ssh.path, 'id_ed25519')).writeAsStringSync('not a real key');
      daemonConfig = Directory(p.join(fakeHome.path, '.config', 'aura_hostd'))..createSync(recursive: true);
      File(p.join(daemonConfig.path, 'config.json')).writeAsStringSync('{"token":"not-real"}');
      roots = WorkspaceRoots(const [], protectedTrees: [ssh.path, daemonConfig.path]);
    });

    test('a credential folder, or a folder inside it, can never be a root', () {
      expect(() => roots.addRoot(ssh.path), throwsA(isA<InvalidRootError>()));
      final inner = Directory(p.join(ssh.path, 'keys'))..createSync();
      expect(() => roots.addRoot(inner.path), throwsA(isA<InvalidRootError>()));
    });

    test('a folder that holds the daemon config can never be a root either', () {
      expect(() => roots.addRoot(p.join(fakeHome.path, '.config')), throwsA(isA<InvalidRootError>()));
    });

    test('a broad root granted before the rule still cannot reach into a protected tree', () {
      // Built straight from a stored grant, as WorkspaceStore does, so addRoot never ran.
      final legacy = WorkspaceRoots(
        [WorkspaceRoot(canonicalPath: File(fakeHome.path).resolveSymbolicLinksSync(), trusted: false)],
        protectedTrees: [ssh.path, daemonConfig.path],
      );
      final root = legacy.all.single;
      expect(() => legacy.requireContained(root, p.join('.ssh', 'id_ed25519')),
          throwsA(isA<ContainmentViolation>()));
      expect(() => legacy.requireContained(root, p.join('.config', 'aura_hostd', 'config.json')),
          throwsA(isA<ContainmentViolation>()));
      expect(legacy.requireContained(root, 'notes.txt'), endsWith('notes.txt'));
    });

    test('a protected folder spelled in another case is refused too (audit D-P3, macOS)', () {
      // A default macOS volume ignores case and resolving symlinks keeps the case you typed, so
      // `~/.SSH` *is* `~/.ssh` there. On Linux this makes a separate folder, which is exactly the
      // case-sensitive comparison macOS used to get: it must still be refused.
      final shouty = Directory(p.join(fakeHome.path, '.SSH'));
      if (!shouty.existsSync()) shouty.createSync();
      File(p.join(shouty.path, 'id_ed25519')).writeAsStringSync('not a real key');
      expect(() => roots.addRoot(shouty.path), throwsA(isA<InvalidRootError>()));

      final legacy = WorkspaceRoots(
        [WorkspaceRoot(canonicalPath: File(fakeHome.path).resolveSymbolicLinksSync(), trusted: false)],
        protectedTrees: [ssh.path, daemonConfig.path],
      );
      expect(() => legacy.requireContained(legacy.all.single, p.join('.SSH', 'id_ed25519')),
          throwsA(isA<ContainmentViolation>()));
    });

    test('an ordinary project folder next to them is still granted', () {
      final project = Directory(p.join(fakeHome.path, 'code', 'shop'))..createSync(recursive: true);
      expect(roots.addRoot(project.path).canonicalPath, isNotEmpty);
    });

    test('the default list names the credential folders and every config location', () {
      final trees = defaultProtectedTrees(
        environment: const {'HOME': '/home/u', 'USERPROFILE': r'C:\Users\u', 'XDG_CONFIG_HOME': '/home/u/.config'},
      ).map((t) => t.replaceAll(r'\', '/')).toList();
      expect(trees.any((t) => t.endsWith('/.ssh')), isTrue);
      expect(trees.any((t) => t.endsWith('/.aws')), isTrue);
      expect(trees.any((t) => t.endsWith('.config/aura_hostd')), isTrue);
    });
  });

  group('WorkspaceRoots.addRoot', () {
    test('accepts an existing directory', () {
      final roots = WorkspaceRoots(const []);
      final root = roots.addRoot(workspaceDir.path);
      expect(root.canonicalPath, File(workspaceDir.path).resolveSymbolicLinksSync());
      expect(roots.all, hasLength(1));
    });

    test('rejects a path that does not exist', () {
      final roots = WorkspaceRoots(const []);
      expect(
        () => roots.addRoot(p.join(tempDir.path, 'does_not_exist')),
        throwsA(isA<InvalidRootError>()),
      );
    });

    test('rejects the filesystem root', () {
      final roots = WorkspaceRoots(const []);
      // On Windows '/' is the current drive's root -- D:\ on the GitHub runner, which a
      // C:\-only denylist let through.
      expect(() => roots.addRoot('/'), throwsA(isA<InvalidRootError>()));
    });

    test('rejects the root of the drive or volume the temp directory lives on', () {
      final roots = WorkspaceRoots(const []);
      final volumeRoot = p.rootPrefix(tempDir.absolute.path);
      expect(() => roots.addRoot(volumeRoot), throwsA(isA<InvalidRootError>()));
    });

    test('rejects a system directory even when it exists', () {
      if (!Directory('/etc').existsSync()) {
        return; // platform without /etc (e.g. a bare Windows runner) -- nothing to assert here.
      }
      final roots = WorkspaceRoots(const []);
      expect(() => roots.addRoot('/etc'), throwsA(isA<InvalidRootError>()));
    });

    test('re-granting the same path updates rather than duplicates', () {
      final roots = WorkspaceRoots(const []);
      roots.addRoot(workspaceDir.path);
      roots.addRoot(workspaceDir.path, trusted: true);
      expect(roots.all, hasLength(1));
      expect(roots.all.single.trusted, isTrue);
    });
  });

  group('WorkspaceRoots.requireContained', () {
    test('allows a file directly inside the root', () {
      final roots = WorkspaceRoots(const []);
      final root = roots.addRoot(workspaceDir.path);
      final resolved = roots.requireContained(root, 'src/main.py');
      expect(resolved, p.join(root.canonicalPath, 'src', 'main.py'));
    });

    test('allows an absolute path that resolves inside the root', () {
      final roots = WorkspaceRoots(const []);
      final root = roots.addRoot(workspaceDir.path);
      final absolute = p.join(root.canonicalPath, 'nested', 'file.txt');
      final resolved = roots.requireContained(root, absolute);
      expect(resolved, absolute);
    });

    test('rejects a relative escape with ".."', () {
      final roots = WorkspaceRoots(const []);
      final root = roots.addRoot(workspaceDir.path);
      expect(
        () => roots.requireContained(root, '../outside.txt'),
        throwsA(isA<ContainmentViolation>()),
      );
    });

    test('rejects an absolute path outside the root', () {
      final roots = WorkspaceRoots(const []);
      final root = roots.addRoot(workspaceDir.path);
      final outside = Directory(p.join(tempDir.path, 'sibling'))..createSync();
      expect(
        () => roots.requireContained(root, p.join(outside.path, 'file.txt')),
        throwsA(isA<ContainmentViolation>()),
      );
    });

    test('rejects a symlink inside the root that points outside it', () {
      if (Platform.isWindows) {
        return; // symlink creation needs elevated privileges on Windows CI runners.
      }
      final outside = Directory(p.join(tempDir.path, 'secret'))..createSync();
      File(p.join(outside.path, 'passwords.txt')).writeAsStringSync('hunter2');

      final roots = WorkspaceRoots(const []);
      final root = roots.addRoot(workspaceDir.path);
      final linkPath = p.join(root.canonicalPath, 'escape_link');
      Link(linkPath).createSync(outside.path);

      expect(
        () => roots.requireContained(root, p.join('escape_link', 'passwords.txt')),
        throwsA(isA<ContainmentViolation>()),
      );
    });

    test('judges a dangling symlink by where it leads: outside is a violation, inside is allowed', () {
      // Found by driving the real daemon: a link to a path that does not exist yet used to
      // surface as a raw "Cannot resolve symbolic links" error (refused by accident, no code).
      if (Platform.isWindows) {
        return; // symlink creation needs elevated privileges on Windows CI runners.
      }
      final outside = Directory(p.join(tempDir.path, 'secret'))..createSync();
      final roots = WorkspaceRoots(const []);
      final root = roots.addRoot(workspaceDir.path);

      Link(p.join(root.canonicalPath, 'dangling_out')).createSync(p.join(outside.path, 'not_yet.txt'));
      expect(
        () => roots.requireContained(root, 'dangling_out'),
        throwsA(isA<ContainmentViolation>()),
      );
      // Relative target that climbs out, through a dangling link.
      Link(p.join(root.canonicalPath, 'dangling_up')).createSync(p.join('..', 'secret', 'x.txt'));
      expect(
        () => roots.requireContained(root, 'dangling_up'),
        throwsA(isA<ContainmentViolation>()),
      );
      // A dangling link that stays inside the root is still writable through.
      Link(p.join(root.canonicalPath, 'dangling_in')).createSync('later.txt');
      expect(
        roots.requireContained(root, 'dangling_in'),
        p.join(root.canonicalPath, 'later.txt'),
      );
      // A link loop is a violation, not a crash.
      Link(p.join(root.canonicalPath, 'loop_a')).createSync('loop_b');
      Link(p.join(root.canonicalPath, 'loop_b')).createSync('loop_a');
      expect(
        () => roots.requireContained(root, 'loop_a'),
        throwsA(isA<ContainmentViolation>()),
      );
    });

    test('rejects a directory junction inside the root that points outside it', () {
      if (!Platform.isWindows) {
        return; // junctions are an NTFS-specific reparse point; nothing to test elsewhere.
      }
      final outside = Directory(p.join(tempDir.path, 'secret_junction_target'))..createSync();
      File(p.join(outside.path, 'passwords.txt')).writeAsStringSync('hunter2');

      final roots = WorkspaceRoots(const []);
      final root = roots.addRoot(workspaceDir.path);
      final junctionPath = p.join(root.canonicalPath, 'escape_junction');

      // Unlike the Windows *symlink* test above (which needs elevation or Developer Mode and so
      // is skipped on ordinary CI runners), a directory junction needs no special privilege to
      // create -- exactly why it's the escape class worth testing separately. `Link` in dart:io
      // always creates a real NTFS *symbolic* link on Windows (`CreateSymbolicLink`); a junction
      // is a different reparse tag (`IO_REPARSE_TAG_MOUNT_POINT` vs `IO_REPARSE_TAG_SYMLINK`) that
      // dart:io has no API for, so this shells out to the same tool that would actually create
      // one, whether from a real attacker or a legitimate pre-existing junction in a project.
      final result = Process.runSync('cmd', ['/c', 'mklink', '/J', junctionPath, outside.path]);
      expect(result.exitCode, 0, reason: 'mklink /J failed: ${result.stderr}');

      // `resolveSymbolicLinksSync` on Windows is backed by CreateFileW *without*
      // FILE_FLAG_OPEN_REPARSE_POINT + GetFinalPathNameByHandle (dart-lang/sdk's
      // runtime/bin/file_win.cc, File::GetCanonicalPath) -- opening a handle that way makes
      // Windows itself transparently follow any reparse point along the path, junction or
      // symlink alike, before the handle is even returned. So this is expected to already pass
      // without any change to containment.dart; the point of this test is proving that (Phase 0
      // desktop audit's "Windows junctions are an untested escape class" finding) rather than
      // fixing a bug in it.
      expect(
        () => roots.requireContained(root, p.join('escape_junction', 'passwords.txt')),
        throwsA(isA<ContainmentViolation>()),
      );
    });

    test('does not require the target to already exist', () {
      final roots = WorkspaceRoots(const []);
      final root = roots.addRoot(workspaceDir.path);
      // A write to a brand-new file must be resolvable for containment purposes even though
      // nothing exists at that path yet.
      final resolved = roots.requireContained(root, 'new/nested/file.txt');
      expect(resolved, p.join(root.canonicalPath, 'new', 'nested', 'file.txt'));
    });
  });

  group('WorkspaceRoots.findContainingRoot', () {
    test('finds the root that contains an absolute path among several granted roots', () {
      final other = Directory(p.join(tempDir.path, 'other'))..createSync();
      final roots = WorkspaceRoots(const []);
      roots.addRoot(other.path);
      final root = roots.addRoot(workspaceDir.path);
      final target = p.join(root.canonicalPath, 'file.txt');
      final found = roots.findContainingRoot(target);
      expect(found?.canonicalPath, root.canonicalPath);
    });

    test('prefers the most specific root when granted roots nest', () {
      // Trust is per root. With /work trusted and /work/vendor granted untrusted, a path under
      // vendor must resolve to vendor, not to the first-granted outer root, or the inner root's
      // narrower trust is silently lost (FSA-006 follow-up).
      final roots = WorkspaceRoots(const []);
      final outer = roots.addRoot(workspaceDir.path);
      final innerDir = Directory(p.join(workspaceDir.path, 'vendor'))..createSync();
      final inner = roots.addRoot(innerDir.path);
      expect(roots.findContainingRoot(p.join(innerDir.path, 'x.txt'))?.canonicalPath,
          inner.canonicalPath);
      expect(roots.findContainingRoot(p.join(workspaceDir.path, 'y.txt'))?.canonicalPath,
          outer.canonicalPath);
    });

    test('returns null when no granted root contains the path', () {
      final roots = WorkspaceRoots(const []);
      roots.addRoot(workspaceDir.path);
      final outside = Directory(p.join(tempDir.path, 'elsewhere'))..createSync();
      expect(roots.findContainingRoot(p.join(outside.path, 'file.txt')), isNull);
    });
  });

  group('setTrusted / removeRoot', () {
    test('setTrusted flips the flag for a granted root', () {
      final roots = WorkspaceRoots(const []);
      final root = roots.addRoot(workspaceDir.path);
      expect(root.trusted, isFalse);
      final updated = roots.setTrusted(workspaceDir.path, true);
      expect(updated?.trusted, isTrue);
    });

    test('setTrusted returns null for an ungranted path', () {
      final roots = WorkspaceRoots(const []);
      expect(roots.setTrusted(workspaceDir.path, true), isNull);
    });

    test('removeRoot removes a granted root', () {
      final roots = WorkspaceRoots(const []);
      roots.addRoot(workspaceDir.path);
      expect(roots.removeRoot(workspaceDir.path), isTrue);
      expect(roots.all, isEmpty);
    });
  });

  // Pure string logic with an explicit style, so the Windows rules run (and are pinned) on every
  // host, not only on the Windows runner.
  group('isFilesystemRoot', () {
    test('every Windows drive root is a root, not just C:', () {
      for (final letter in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'.split('')) {
        for (final path in ['$letter:\\', '$letter:/', '$letter:', '${letter.toLowerCase()}:\\']) {
          expect(isFilesystemRoot(path, style: p.Style.windows), isTrue, reason: path);
        }
      }
    });

    test('Windows current-drive, UNC and long-path roots are roots', () {
      for (final path in [
        r'\',
        r'\\server',
        r'\\server\share',
        r'\\server\share\',
        '//server/share/',
        r'\\?\D:\',
        r'\\?\UNC\server\share',
        r'\\.\E:\',
        r'C:\..',
        r'C:\foo\..',
      ]) {
        expect(isFilesystemRoot(path, style: p.Style.windows), isTrue, reason: path);
      }
    });

    test('a folder on a Windows drive or share is not a root', () {
      for (final path in [
        r'C:\Users\me\project',
        r'D:\a',
        r'D:\a\AURA-AI\aura_hostd',
        r'\\server\share\project',
        r'\\?\D:\work',
        r'\\?\UNC\server\share\project',
        r'relative\path',
      ]) {
        expect(isFilesystemRoot(path, style: p.Style.windows), isFalse, reason: path);
      }
    });

    test('POSIX: only / is a root', () {
      expect(isFilesystemRoot('/', style: p.Style.posix), isTrue);
      expect(isFilesystemRoot('//', style: p.Style.posix), isTrue);
      expect(isFilesystemRoot('/home/me/project', style: p.Style.posix), isFalse);
      expect(isFilesystemRoot('/etc', style: p.Style.posix), isFalse);
      expect(isFilesystemRoot('relative', style: p.Style.posix), isFalse);
    });
  });

  group('openWithin: a folder inside a granted one', () {
    late Directory temp;
    late String outer;
    late String inner;
    late WorkspaceRoots roots;

    setUp(() {
      temp = Directory.systemTemp.createTempSync('aura_hostd_within_');
      final base = temp.resolveSymbolicLinksSync();
      outer = (Directory(p.join(base, 'work'))..createSync()).path;
      inner = (Directory(p.join(outer, 'shop', 'app'))..createSync(recursive: true)).path;
      Directory(p.join(base, 'work-other')).createSync();
      roots = WorkspaceRoots(const []);
    });
    tearDown(() => temp.deleteSync(recursive: true));

    test('opens with the trust of the folder around it, and only when one is granted', () {
      expect(roots.openWithin(inner), isNull);
      expect(roots.all, isEmpty);
      roots.addRoot(outer, trusted: true);
      final opened = roots.openWithin(inner)!;
      expect((opened.canonicalPath, opened.trusted, opened.within), (inner, true, outer));
      expect(roots.openWithin(inner)!.canonicalPath, inner);
      expect(roots.all, hasLength(2), reason: 'listed once');
      expect(roots.openWithin(outer)!.within, isNull);
    });

    test('a folder beside it, a missing one and a link that leads out are not covered', () {
      roots.addRoot(outer);
      expect(roots.openWithin(p.join(p.dirname(outer), 'work-other')), isNull);
      expect(roots.openWithin(p.join(outer, 'nothing')), isNull);
      final link = Link(p.join(outer, 'out'))..createSync(p.join(p.dirname(outer), 'work-other'));
      expect(roots.openWithin(link.path), isNull);
      expect(roots.all, hasLength(1));
    });

    test('trust and revocation of the outer folder reach it, and survive a restart', () {
      roots.addRoot(outer, trusted: true);
      roots.openWithin(inner);
      roots.openWithin(p.dirname(inner)); // between the two
      roots = WorkspaceRoots([for (final r in roots.all) WorkspaceRoot.fromJson(jsonDecode(jsonEncode(r.toJson())) as Map<String, dynamic>)]);
      roots.setTrusted(outer, false);
      expect(roots.all.map((r) => r.trusted), everyElement(isFalse));
      expect(roots.removeRoot(outer), isTrue);
      expect(roots.all, isEmpty, reason: 'nothing stays shared behind the person\'s back');
    });

    test('a folder opened inside an opened one goes with the granted one too', () {
      roots.addRoot(outer);
      roots.openWithin(p.dirname(inner));
      expect(roots.openWithin(inner)!.within, outer);
    });

    test('a folder the person granted themselves keeps its own trust and stays', () {
      roots.addRoot(outer, trusted: true);
      roots.addRoot(inner);
      expect(roots.openWithin(inner)!.trusted, isFalse);
      roots.removeRoot(outer);
      expect(roots.all.single.canonicalPath, inner);
    });
  });
}
