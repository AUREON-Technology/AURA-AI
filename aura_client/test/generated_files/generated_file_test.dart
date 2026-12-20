import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/generated_files/data/generated_file.dart';
import 'package:flutter_test/flutter_test.dart';

const _pdf = {
  'id': 'doc_0123456789abcdef01234567',
  'name': 'Q4 sales by region.pdf',
  'kind': 'document',
  'media_type': 'application/pdf',
  'size_bytes': 184000,
  'page_count': 1,
  'width': null,
  'height': null,
  'duration_s': null,
  'language': 'en',
  'ai_generated': false,
  'has_preview': true,
  'created_at': '2026-12-20T18:00:00Z',
  'expires_at': null,
};

const _image = {
  'id': 'doc_image',
  'name': 'Sunset over Cairo.png',
  'kind': 'image',
  'media_type': 'image/png',
  'size_bytes': 1258291,
  'width': 1024,
  'height': 576,
  'ai_generated': true,
  'has_preview': true,
  'created_at': '2026-12-20T18:01:00Z',
  'expires_at': '2027-01-19T18:01:00Z',
};

void main() {
  group('GeneratedFile', () {
    test('reads a FileRef', () {
      final f = GeneratedFile.tryParse(_pdf)!;
      expect(f.id, 'doc_0123456789abcdef01234567');
      expect(f.kind, 'document');
      expect(f.pageCount, 1);
      expect(f.width, isNull);
      expect(f.hasPreview, isTrue);
      expect(f.aiGenerated, isFalse);
      expect(f.createdAt, DateTime.utc(2026, 12, 20, 18));
      expect(f.expiresAt, isNull);
      expect(f.typeLabel, 'PDF');
    });

    test('an image is AI-made and expires', () {
      final f = GeneratedFile.tryParse(_image)!;
      expect(f.isImageLike, isTrue);
      expect(f.aiGenerated, isTrue);
      expect(f.expiredAt(DateTime.utc(2027, 1, 1)), isFalse);
      expect(f.expiredAt(DateTime.utc(2027, 2, 1)), isTrue);
    });

    test('round-trips through its JSON', () {
      for (final raw in [_pdf, _image]) {
        final f = GeneratedFile.tryParse(raw)!;
        final again = GeneratedFile.tryParse(f.toJson())!;
        expect(again.toJson(), f.toJson());
      }
    });

    test('skips entries without an id and reads an unknown kind as a document', () {
      final files = GeneratedFile.listFrom([
        {'name': 'no id.pdf'},
        'not a map',
        {'id': 'doc_x', 'name': 'deck.pptx', 'kind': 'slides'},
      ]);
      expect(files, hasLength(1));
      expect(files.single.kind, 'document');
      expect(GeneratedFile.listFrom(null), isEmpty);
    });

    test('Markdown and CSV preview in the app; the type comes from the media type without a name extension', () {
      expect(const GeneratedFile(id: 'a', name: 'notes', kind: 'text', mediaType: 'text/markdown').previewsInApp, isTrue);
      expect(const GeneratedFile(id: 'b', name: 'data', kind: 'sheet', mediaType: 'text/csv').isCsv, isTrue);
      const xlsx = GeneratedFile(
        id: 'c',
        name: 'budget',
        kind: 'sheet',
        mediaType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      );
      expect(xlsx.previewsInApp, isFalse);
      expect(xlsx.typeLabel, 'XLSX');
    });

    test('sizes and durations read as on the card', () {
      expect(formatFileBytes(184000), '180 KB');
      expect(formatFileBytes(1258291), '1.2 MB');
      expect(formatFileBytes(1024 * 1024 * 1024), '1 GB');
      expect(formatDuration(20), '0:20');
      expect(formatDuration(65.4), '1:05');
    });

    test('capabilities: off unless the server says', () {
      expect(GeneratedMediaCapabilities.fromCapabilities({}).images, isFalse);
      final on = GeneratedMediaCapabilities.fromCapabilities({
        'generated_media': {'files': true, 'images': true, 'code_files': false, 'videos': false, 'max_file_bytes': 10485760},
      });
      expect(on.images, isTrue);
      expect(on.files, isTrue);
      expect(on.videos, isFalse);
      expect(on.maxFileBytes, 10485760);
    });
  });

  group('TurnMeta files', () {
    test('the done frame carries the files and they survive the stored JSON', () {
      final event = SseChatEvent.fromWire('done', {
        'turn_id': 't1',
        'files': [_pdf, _image],
      });
      final meta = event.turnMeta!;
      expect(meta.files.map((f) => f.id), ['doc_0123456789abcdef01234567', 'doc_image']);
      final restored = TurnMeta.decode(meta.encode());
      expect(restored.files, hasLength(2));
      expect(restored.files.last.aiGenerated, isTrue);
      expect(restored.displayFiles.map((f) => f.name), ['Q4 sales by region.pdf', 'Sunset over Cairo.png']);
    });

    test('a turn saved before files existed still loads, with none', () {
      final meta = TurnMeta.decode('{"turn_id":"old","steps":[{"step_id":"s1","status":"done"}]}');
      expect(meta.turnId, 'old');
      expect(meta.files, isEmpty);
      expect(meta.displayFiles, isEmpty);
      expect(meta.encode(), isNot(contains('"files"')));
    });

    test('before done, the files come from the finished steps, once each', () {
      final step = SseChatEvent.fromWire('step', {
        'step_id': 's1',
        'kind': 'tool',
        'tool': 'make_file',
        'status': 'done',
        'files': [_pdf],
      }).step!;
      final steps = <TurnStep>[];
      upsertStep(steps, const TurnStep(stepId: 's1', status: 'running', tool: 'make_file'));
      upsertStep(steps, step);
      // A later frame of the same step that does not repeat the files keeps them.
      upsertStep(steps, const TurnStep(stepId: 's1', status: 'done'));
      upsertStep(steps, TurnStep(stepId: 's2', status: 'done', files: [GeneratedFile.tryParse(_pdf)!]));
      final meta = TurnMeta(steps: steps);
      expect(meta.displayFiles.map((f) => f.id), ['doc_0123456789abcdef01234567']);
      final restored = TurnMeta.decode(meta.encode());
      expect(restored.steps.first.files.single.name, 'Q4 sales by region.pdf');
      expect(restored.displayFiles, hasLength(1));
    });
  });
}
