// ADR-095: what a file's card says, in English and Arabic, from the codes and counts the server sends.

import 'package:aura_client/core/files/file_details.dart';
import 'package:aura_client/core/files/file_words.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_ar.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';

final AppLocalizations en = AppLocalizationsEn();
final AppLocalizations ar = AppLocalizationsAr();

FileDetails _file(Map<String, Object?> json) => FileDetails.fromJson(json);

void main() {
  setUpAll(() => initializeDateFormatting());

  test('a file is named by what it is, with its one count', () {
    final cases = {
      _file({'type': 'docx', 'label': 'Word document', 'family': 'document'}): 'Word',
      _file({'type': 'pdf', 'family': 'document', 'pages': 60}): 'PDF · 60 pages',
      _file({'type': 'xls', 'family': 'sheet'}): 'Excel 97',
      _file({'type': 'xlsx', 'family': 'sheet', 'sheets': 3}): 'Excel · 3 sheets',
      _file({'type': 'eml', 'family': 'email', 'files': 1}): 'email · 1 attachment',
      _file({'type': 'rar', 'family': 'archive', 'files': 23}): '23 files',
      _file({'type': 'm4a', 'family': 'audio', 'seconds': 1860}): 'recording · 31 min',
      _file({'type': 'png', 'family': 'image'}): 'picture',
      _file({'type': 'heic', 'family': 'image'}): 'photo',
      _file({'type': '7z', 'family': 'archive'}): '7-Zip',
      _file({'type': 'stl', 'family': 'model'}): '3D model',
      // A type this app was built before: the server's own name for it.
      _file({'type': 'new_type', 'label': 'Brand new format', 'family': 'document'}): 'Brand new format',
    };
    cases.forEach((file, words) => expect(fileTypeLine(en, file), words));
    expect(fileTypeLine(ar, _file({'type': 'xls', 'family': 'sheet'})), 'إكسل قديم');
    expect(fileTypeLine(ar, _file({'type': 'rar', 'family': 'archive', 'files': 2})), 'ملفين');
  });

  test('each state has one plain line', () {
    String line(String status, Map<String, Object?> json, {String state = 'ready'}) =>
        fileReadState(en, status, _file(json), state: state).text;
    expect(line('read', {'type': 'docx'}), 'Read in full');
    expect(line('read', {'type': 'xlsx', 'family': 'sheet', 'rows': 9, 'totals': 2}), 'Read in full, totals worked out');
    expect(line('read', {'type': 'png', 'family': 'image', 'words_only': true}), 'Words read');
    expect(line('read', {'type': 'mp4', 'family': 'video', 'seconds': 120, 'pictures': 12}), 'Sound and 12 pictures read');
    expect(line('partly_read', {'reason': 'pages', 'pages': 60, 'unread_pages': 18}), '42 of 60 pages read');
    expect(line('partly_read', {'reason': 'members', 'files': 23, 'files_read': 22}), '22 read, 1 by name only');
    expect(line('partly_read', {'reason': 'seconds', 'read_seconds': 1800}), 'First 30 minutes listened to');
    expect(line('partly_read', {'reason': 'cut'}), 'Partly read');
    expect(line('unreadable', {'type': 'fig', 'reason': 'unsupported'}), 'Name and details only');
    expect(line('unreadable', {'reason': 'password'}), 'Locked with a password');
    expect(line('unreadable', {'reason': 'program', 'claimed': 'pdf'}), 'Not a PDF. AURA never opens programs');
    expect(line('', {}, state: 'reading'), 'Reading…');
    expect(line('', {'progress_done': 12, 'progress_total': 30, 'progress_unit': 'minutes'}, state: 'reading'),
        'Listened to 12 of 30 min…');
    expect(line('unreadable', {}, state: 'failed'), "Couldn't finish reading it. Attach it again");
    expect(fileReadState(ar, 'unreadable', _file({'reason': 'unsupported'})).text, 'الاسم والتفاصيل بس');
  });

  test('a file AURA cannot read comes with a way to get it read, when there is one', () {
    String? advice(Map<String, Object?> json) => fileAdvice(en, _file(json));
    expect(advice({'type': 'fig', 'family': 'design'}), contains('PDF or PNG'));
    expect(advice({'type': 'xls', 'family': 'sheet'}), contains('.xlsx'));
    expect(advice({'type': 'rar', 'family': 'archive'}), contains('ZIP'));
    expect(advice({'type': 'docx', 'reason': 'password'}), contains('password'));
    expect(advice({'type': 'exe', 'family': 'program', 'reason': 'program'}), isNull);
    expect(advice({'type': 'mp3', 'family': 'audio', 'reason': 'needs_converter'}), isNull);
  });

  test('when it was added reads as a person would say it', () {
    final now = DateTime(2027, 1, 2, 20);
    expect(fileAdded(en, DateTime(2027, 1, 2, 18, 10), now: now).replaceAll('\u202f', ' '), 'Today, 6:10 PM');
    expect(fileAdded(en, DateTime(2026, 12, 28, 18, 10), now: now), startsWith('Dec 28'));
  });

  test('nothing from an older server is not an error', () {
    expect(FileDetails.fromJson(null).isKnown, isFalse);
    expect(FileDetails.fromJson('x').isKnown, isFalse);
  });
}
