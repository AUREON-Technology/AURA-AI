/// What the menu's search looks through: the chats on this device by name and by what was said in
/// them, the files AURA made and the documents the person added, and their tasks.
library;

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/knowledge/knowledge_center.dart' show knowledgeCenterProvider;
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';
import 'package:aura_client/features/chat/data/chats_list_activity.dart' show chatPreviewFrom;
import 'package:aura_client/features/generated_files/data/generated_file.dart';
import 'package:aura_client/features/generated_files/data/generated_files_repository.dart';
import 'package:aura_client/features/knowledge/domain/knowledge_document.dart';
import 'package:drift/drift.dart' show OrderingTerm;

/// [text] as a search compares it: lower case, with the letters Arabic writers use for each other
/// (أ إ آ and ا, ة and ه, ى and ي) made one. The result has the length of [text], so a match found in
/// it can be cut out of the original.
String foldForSearch(String text) {
  final lower = text.toLowerCase();
  final base = lower.length == text.length ? lower : text;
  return base.replaceAllMapped(_arabicVariants, (m) => _arabicFold[m[0]]!);
}

const _arabicFold = {'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ٱ': 'ا', 'ة': 'ه', 'ى': 'ي'};
final _arabicVariants = RegExp('[أإآٱةى]');

/// One message a search can find.
class ChatText {
  ChatText({required this.conversationId, required this.at, required this.text}) : folded = foldForSearch(text);

  final String conversationId;
  final DateTime at;

  /// What was said, on one line, without its Markdown marks.
  final String text;
  final String folded;
}

/// The messages read so far, newest first, and whether that is all of them.
typedef ChatTexts = ({List<ChatText> texts, bool done});

/// The messages of this device's chats, for the search page only. They are encrypted in the database,
/// so a query cannot match them there: they are read and decrypted a page at a time, giving the screen
/// its turn between pages, and forgotten when the page closes. The newest [maxMessages] are read.
class ChatTextIndex extends Notifier<ChatTexts> {
  static const pageSize = 100;
  static const maxMessages = 5000;

  bool _started = false;

  @override
  ChatTexts build() {
    _started = false;
    return (texts: const [], done: false);
  }

  /// Reads the messages, once.
  Future<void> start() async {
    if (_started) return;
    _started = true;
    final db = ref.read(databaseProvider);
    final read = <ChatText>[];
    for (var offset = 0; offset < maxMessages; offset += pageSize) {
      final query = db.selectOnly(db.messages)
        ..addColumns([db.messages.conversationId, db.messages.content, db.messages.createdAt])
        ..where(db.messages.role.isIn(const ['user', 'assistant']))
        ..orderBy([OrderingTerm.desc(db.messages.createdAt)])
        ..limit(pageSize, offset: offset);
      final rows = await query.get();
      if (!ref.mounted) return;
      for (final row in rows) {
        final text = chatPreviewFrom(row.readWithConverter(db.messages.content) ?? '', maxLength: 20000);
        if (text == null) continue;
        read.add(ChatText(
          conversationId: row.read(db.messages.conversationId)!,
          at: row.read(db.messages.createdAt)!.toLocal(),
          text: text,
        ));
      }
      final last = rows.length < pageSize || offset + pageSize >= maxMessages;
      state = (texts: List.unmodifiable(read), done: last);
      if (last) return;
      await Future<void>.delayed(Duration.zero);
      if (!ref.mounted) return;
    }
  }
}

final chatTextIndexProvider = NotifierProvider.autoDispose<ChatTextIndex, ChatTexts>(ChatTextIndex.new);

/// A chat a search found.
class ChatHit {
  const ChatHit({required this.id, required this.title, this.snippet, this.at});

  final String id;
  final String title;

  /// The words around the match in its newest matching message; null when only its name matches.
  final String? snippet;

  /// That message's time.
  final DateTime? at;
}

/// The chats that hold [query]: by name first, then by what was said, each newest first ([sessions]
/// arrives in that order). Pure, so the rules are testable on their own.
List<ChatHit> searchChats({
  required String query,
  required List<String> sessions,
  required Map<String, String> labels,
  required List<ChatText> texts,
}) {
  final needle = foldForSearch(query.trim());
  if (needle.isEmpty) return const [];
  final said = <String, ChatText>{};
  // One letter is in nearly every message, so it is looked for in the names alone.
  if (needle.length > 1) {
    for (final text in texts) {
      if (!said.containsKey(text.conversationId) && text.folded.contains(needle)) {
        said[text.conversationId] = text;
      }
    }
  }
  ChatHit hit(String id) {
    final text = said[id];
    return ChatHit(
      id: id,
      title: labels[id]!,
      snippet: text == null ? null : snippetAround(text.text, text.folded.indexOf(needle), needle.length),
      at: text?.at,
    );
  }

  final named = [for (final id in sessions) if (foldForSearch(labels[id]!).contains(needle)) id];
  final namedSet = named.toSet();
  return [
    for (final id in named) hit(id),
    for (final id in sessions) if (!namedSet.contains(id) && said.containsKey(id)) hit(id),
  ];
}

/// About [width] characters of [text] around the match at [start], cut at spaces.
String snippetAround(String text, int start, int length, {int width = 90}) {
  if (text.length <= width) return text;
  final before = (width - length) ~/ 3;
  var from = (start - before).clamp(0, text.length);
  if (from > 0) {
    final space = text.indexOf(' ', from);
    if (space != -1 && space < start) from = space + 1;
  }
  var to = (from + width).clamp(0, text.length);
  if (to < start + length) to = start + length;
  if (to < text.length) {
    final space = text.lastIndexOf(' ', to);
    if (space > start + length) to = space;
  }
  return '${from > 0 ? '…' : ''}${text.substring(from, to)}${to < text.length ? '…' : ''}';
}

/// The files a search looks through, by name.
class SearchableFiles {
  const SearchableFiles({this.made = const [], this.documents = const [], this.incomplete = false});

  /// What AURA made, newest first.
  final List<GeneratedFile> made;

  /// What the person added to Knowledge.
  final List<KnowledgeDocument> documents;

  /// Something could not be asked, so a file may be missing.
  final bool incomplete;
}

/// How many pages of made files a search reads (the server's largest page is 100).
const _filePages = 3;

/// The files, asked once while the search page is open. An account or a server without one of the
/// two lists has none of it; only an answer that did not come makes the search incomplete.
final searchableFilesProvider = FutureProvider.autoDispose<SearchableFiles>((ref) async {
  var incomplete = false;
  Future<List<T>> orNone<T>(Future<List<T>> Function() ask) async {
    try {
      return await ask();
    } catch (error) {
      if (leavesListUnknown(error)) incomplete = true;
      return const [];
    }
  }

  final files = ref.read(generatedFilesRepositoryProvider);
  final results = await (
    orNone<GeneratedFile>(() async {
      final all = <GeneratedFile>[];
      String? cursor;
      for (var page = 0; page < _filePages; page++) {
        final answer = await files.list(before: cursor, limit: 100);
        all.addAll(answer.files);
        cursor = answer.nextCursor;
        if (cursor == null) break;
      }
      return all;
    }),
    orNone<KnowledgeDocument>(() => ref.read(knowledgeCenterProvider).listDocuments()),
  ).wait;
  return SearchableFiles(made: results.$1, documents: results.$2, incomplete: incomplete);
}, retry: (_, _) => null);

/// Every task, whatever filter the Tasks page is on, without those being deleted.
final searchableTasksProvider = StreamProvider.autoDispose<List<Task>>((ref) {
  final db = ref.watch(databaseProvider);
  final deleting = ref.watch(undoableDeletesProvider);
  return (db.select(db.tasks)
        ..orderBy([(t) => OrderingTerm.asc(t.isCompleted), (t) => OrderingTerm.desc(t.createdAt)]))
      .watch()
      .map((all) => [for (final t in all) if (!deleting.contains(taskUndoKey(t.id))) t]);
});
