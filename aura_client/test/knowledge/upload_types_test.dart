// For a server from before ADR-095 the picker offers what it accepts: PDF, Markdown, text and HTML,
// by extension; no extension means PDF. A newer one takes every type (see any_file_upload_test.dart).

import 'package:aura_client/features/knowledge/presentation/add_document_sheet.dart';
import 'package:aura_client/features/knowledge/presentation/knowledge_view_model.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('the picker offers every extension an older server supports', () {
    // pdf; md, markdown; txt, text; html, htm.
    expect(kKnowledgeUploadExtensions, containsAll(['pdf', 'md', 'markdown', 'txt', 'text', 'html', 'htm']));
    expect(kKnowledgeUploadExtensions, isNot(contains('docx')));
  });

  test('only a PDF (or a name with no extension) reads as a PDF', () {
    expect(isPdfFileName('report.pdf'), isTrue);
    expect(isPdfFileName('REPORT.PDF'), isTrue);
    expect(isPdfFileName('scan'), isTrue);
    expect(isPdfFileName('notes.md'), isFalse);
    expect(isPdfFileName('page.html'), isFalse);
    expect(isPdfFileName('readme.txt'), isFalse);
    expect(isPdfFileName(r'C:\docs\paper.pdf'), isTrue);
    expect(isPdfFileName('/home/me/paper.v2.md'), isFalse);
  });
}
