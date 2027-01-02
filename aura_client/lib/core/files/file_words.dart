/// A file's type, size and state in the person's language. One place, so a chat, the Library and a
/// project say the same thing about the same file.
library;

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'file_details.dart';

/// `2.1 MB`, `48 KB`.
String fileSize(AppLocalizations l10n, int bytes) {
  if (bytes >= 1024 * 1024) return l10n.fileSizeMb((bytes / (1024 * 1024)).toStringAsFixed(1));
  if (bytes >= 1024) return l10n.fileSizeKb((bytes / 1024).round().toString());
  return l10n.fileSizeBytes(bytes);
}

/// `Word`, `Excel 97`, `Figma design`. A type the app has no word for keeps the server's.
String fileTypeName(AppLocalizations l10n, FileDetails file) {
  final code = switch (file.type) {
    'tsv' => 'csv',
    '7z' => 'sevenzip',
    // Every picture, recording or film people send goes by what it is, not by its format.
    'png' || 'jpeg' || 'gif' || 'bmp' || 'tiff' || 'webp' || 'avif' || 'ico' => 'picture',
    final type when file.family == 'audio' && type.isNotEmpty => 'recording',
    final type when file.family == 'video' && type.isNotEmpty => 'video',
    final type when file.family == 'model' && type.isNotEmpty => 'model',
    final type => type,
  };
  return l10n.fileTypeName(code, file.label);
}

/// The type with the one count that goes with it: `PDF · 60 pages`, `23 files`, `recording, 31 min`.
String fileTypeLine(AppLocalizations l10n, FileDetails file) {
  final name = fileTypeName(l10n, file);
  if (file.family == 'archive' && file.files > 0) return l10n.fileCountFiles(file.files);
  final count = switch (file.family) {
    'email' when file.files > 0 => l10n.fileCountAttachments(file.files),
    'audio' || 'video' when file.seconds > 0 => l10n.fileCountMinutes(_minutes(file.seconds)),
    'slides' when file.pages > 0 => l10n.fileCountSlides(file.pages),
    _ when file.sheets > 0 => l10n.fileCountSheets(file.sheets),
    _ when file.pages > 0 => l10n.fileCountPages(file.pages),
    _ => '',
  };
  return count.isEmpty ? name : '$name · $count';
}

int _minutes(int seconds) => seconds <= 60 ? 1 : (seconds / 60).round();

/// What a file's card says it came to, and how it should look.
enum FileTone { good, partial, quiet, warning, working }

typedef FileState = ({String text, FileTone tone});

Color fileToneColor(AuraPalette palette, FileTone tone) => switch (tone) {
      FileTone.good => palette.success,
      FileTone.partial => palette.warning,
      FileTone.warning => palette.danger,
      FileTone.quiet || FileTone.working => palette.textSecondary,
    };

/// How much of a file was read, in one plain line. [status] is the server's `read`, `partly_read`
/// or `unreadable`; [state] is `ready`, `reading` or `failed`.
FileState fileReadState(AppLocalizations l10n, String status, FileDetails file, {String state = 'ready'}) {
  if (state == 'reading') return (text: _progress(l10n, file), tone: FileTone.working);
  if (state == 'failed') return (text: l10n.fileReadFailed, tone: FileTone.warning);
  if (status == 'unreadable') {
    return switch (file.reason) {
      'program' when file.claimed.isNotEmpty =>
        (text: l10n.fileDisguisedProgram(file.claimed.toUpperCase()), tone: FileTone.warning),
      'program' => (text: l10n.fileProgram, tone: FileTone.quiet),
      'password' => (text: l10n.fileLocked, tone: FileTone.quiet),
      'empty' => (text: l10n.fileEmpty, tone: FileTone.quiet),
      'damaged' => (text: l10n.fileDamaged, tone: FileTone.quiet),
      'allowance' => (text: l10n.fileAllowanceUsed, tone: FileTone.quiet),
      _ => (text: l10n.fileNameOnly, tone: FileTone.quiet),
    };
  }
  if (status == 'partly_read') {
    final byName = file.files - file.filesRead;
    return (
      text: switch (file.reason) {
        'pages' when file.pages > 0 => l10n.filePagesRead(file.pages - file.unreadPages, file.pages),
        'members' when byName > 0 => l10n.fileMembersRead(file.filesRead, byName),
        'seconds' when file.readSeconds > 0 => l10n.fileMinutesRead(_minutes(file.readSeconds)),
        _ => l10n.filePartlyRead,
      },
      tone: FileTone.partial,
    );
  }
  if (file.pictures > 0) return (text: l10n.fileFilmRead(file.pictures), tone: FileTone.good);
  if (file.wordsOnly) return (text: l10n.fileWordsRead, tone: FileTone.good);
  if (file.totals > 0 || (file.rows > 0 && file.family == 'sheet')) {
    return (text: l10n.fileReadWithTotals, tone: FileTone.good);
  }
  return (text: l10n.fileReadInFull, tone: FileTone.good);
}

String _progress(AppLocalizations l10n, FileDetails file) {
  if (file.progressTotal <= 0) return l10n.fileReading;
  return file.progressUnit == 'minutes'
      ? l10n.fileListening(file.progressDone, file.progressTotal)
      : l10n.fileReadingPages(file.progressDone, file.progressTotal);
}

/// What the person can do to have a file read that AURA cannot, or null when nothing would help.
String? fileAdvice(AppLocalizations l10n, FileDetails file) {
  if (file.reason == 'password') return l10n.fileAdvicePassword;
  if (const {'program', 'empty', 'damaged', 'allowance'}.contains(file.reason)) return null;
  return switch (file.type) {
    'fig' => l10n.fileAdviceFigma,
    'doc' || 'pages' || 'ole' || 'wpd' => l10n.fileAdviceWord,
    'xls' || 'xlsb' || 'numbers' => l10n.fileAdviceExcel,
    'ppt' || 'key' => l10n.fileAdviceSlides,
    'heic' || 'avif' => l10n.fileAdviceJpeg,
    'rar' || '7z' || 'zst' || 'cab' => l10n.fileAdviceZip,
    _ => switch (file.family) {
        'design' || 'model' => l10n.fileAdvicePdfOrPng,
        'database' => l10n.fileAdviceCsv,
        'audio' || 'video' || 'image' || 'music' || 'font' => null,
        _ => l10n.fileAdvicePdf,
      },
  };
}

IconData fileIcon(FileDetails file) => switch (file.family) {
      'sheet' => Icons.table_chart_outlined,
      'slides' => Icons.slideshow_outlined,
      'image' => Icons.image_outlined,
      'audio' || 'music' => Icons.mic_none,
      'video' => Icons.movie_outlined,
      'archive' => Icons.folder_zip_outlined,
      'email' => Icons.mail_outline,
      'design' || 'model' => Icons.design_services_outlined,
      'database' => Icons.storage_outlined,
      'program' => Icons.warning_amber_outlined,
      _ => Icons.description_outlined,
    };

/// `Today, 6:10 PM` or `Dec 28, 6:10 PM`.
String fileAdded(AppLocalizations l10n, DateTime at, {DateTime? now}) {
  final local = at.toLocal(), today = now ?? DateTime.now();
  final time = DateFormat.jm(l10n.localeName).format(local);
  final sameDay = local.year == today.year && local.month == today.month && local.day == today.day;
  return sameDay ? l10n.fileAddedToday(time) : '${DateFormat.MMMd(l10n.localeName).format(local)}, $time';
}
