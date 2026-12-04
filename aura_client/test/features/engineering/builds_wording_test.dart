// Phone Engineer tab, phase 1 (decision P9): what were called Engineer "Projects" are Builds on
// screen, in both languages. "Project" is left free for the folder of chats and files to come.

import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

Map<String, String> _arb(String locale) {
  final all = jsonDecode(File('lib/l10n/app_$locale.arb').readAsStringSync()) as Map<String, dynamic>;
  return {
    for (final entry in all.entries)
      if (!entry.key.startsWith('@')) entry.key: entry.value as String,
  };
}

const _renamed = <String, (String, String)>{
  'newProjectTitle': ('New build', 'بناء جديد'),
  'agentTasksTitle': ('Builds', 'عمليات البناء'),
  'engineeringTasksTooltip': ('Builds', 'عمليات البناء'),
  'agentTasksSentTitle': ('Recent builds', 'عمليات البناء الأخيرة'),
  'historyProjectsHeading': ('Builds in progress', 'عمليات بناء جارية'),
  'historySeeAllProjects': ('See all builds', 'عرض كل عمليات البناء'),
  'notifTaskFinishedTitle': ('Build finished', 'البناء خلص'),
  'notifTaskStoppedTitle': ('Build stopped', 'البناء وقف'),
};

/// Strings about the job (a build). The two left out say "project" and mean the code itself.
Iterable<String> _jobKeys(Map<String, String> arb) => arb.keys.where((key) =>
    RegExp(r'^(newProject|agentTask|history|notifTask|engineeringTasks)').hasMatch(key) &&
    key != 'agentTaskStepPackage' &&
    key != 'agentTaskZipExpired');

void main() {
  test('the renamed strings read "build" in both languages', () {
    final en = _arb('en');
    final ar = _arb('ar');
    for (final MapEntry(key: key, value: (english, arabic)) in _renamed.entries) {
      expect(en[key], english, reason: '$key (en)');
      expect(ar[key], arabic, reason: '$key (ar)');
    }
  });

  test('no string about the job still calls it a project', () {
    final en = _arb('en');
    final ar = _arb('ar');
    final english = [
      for (final key in _jobKeys(en))
        if (RegExp(r'\bprojects?\b', caseSensitive: false).hasMatch(en[key]!)) '$key: ${en[key]}',
    ];
    final arabic = [
      for (final key in _jobKeys(ar))
        if (RegExp('مشروع|مشاريع').hasMatch(ar[key]!)) '$key: ${ar[key]}',
    ];
    expect(english, isEmpty);
    expect(arabic, isEmpty);
  });

  // "Project" keeps meaning the code, and You's goal projects keep their name.
  test('strings that mean the code or a goal project are left alone', () {
    final en = _arb('en');
    expect(en['agentTaskStepPackage'], 'Package the project as a ZIP');
    expect(en['projectsTitle'], 'Projects');
    expect(en['projectsNew'], 'New Project');
  });
}
