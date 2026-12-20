import 'dart:convert';
import 'dart:typed_data';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/generated_files/data/generated_files_repository.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late List<http.Request> requests;

  ProviderContainer containerWith(Future<http.Response> Function(http.Request) handler) {
    requests = [];
    final container = ProviderContainer(
      overrides: [
        tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
        auraApiClientProvider.overrideWith(
          (ref) => AuraApiClient(
            ref,
            httpClient: MockClient((request) {
              requests.add(request);
              return handler(request);
            }),
          ),
        ),
      ],
    );
    addTearDown(container.dispose);
    return container;
  }

  setUpAll(() async => EncryptionService.init());

  test('list reads the page, its cursor and the usage, with the signed-in headers', () async {
    final container = containerWith((request) async => http.Response(
          jsonEncode({
            'files': [
              {'id': 'doc_a', 'name': 'a.pdf', 'kind': 'document', 'media_type': 'application/pdf', 'size_bytes': 10, 'source_kind': 'chat', 'source_id': 'c1'},
            ],
            'next_cursor': 'cur2',
            'usage': {
              'used_bytes': 327155712,
              'allowed_bytes': 1073741824,
              'files': 25,
              'retention_days': 30,
              'month': {
                'files': {'used': 18, 'allowed': 300},
                'images': {'used': 7, 'allowed': 200},
                'videos': {'used': 2, 'allowed': 20},
              },
            },
          }),
          200,
        ));
    final page = await container.read(generatedFilesRepositoryProvider).list(kind: 'image', before: 'cur1', limit: 20);
    final request = requests.single;
    expect(request.method, 'GET');
    expect(request.url.path, '/api/v3/files');
    expect(request.url.queryParameters, {'limit': '20', 'before': 'cur1', 'kind': 'image'});
    expect(request.headers['Authorization'], 'Bearer jwt-test');
    expect(page.files.single.sourceId, 'c1');
    expect(page.nextCursor, 'cur2');
    expect(page.usage.retentionDays, 30);
    expect(page.usage.monthImages.used, 7);
    expect(page.usage.monthVideos.allowed, 20);
    expect(page.usage.usedFraction, closeTo(0.305, 0.001));
  });

  test('download returns the bytes; a 404 is a file that is gone', () async {
    final container = containerWith((request) async => request.url.path.endsWith('/doc_gone')
        ? http.Response('{"error":"not_found"}', 404)
        : http.Response.bytes([1, 2, 3], 200, headers: {'content-type': 'application/pdf'}));
    final repo = container.read(generatedFilesRepositoryProvider);
    expect(await repo.download('doc_a'), Uint8List.fromList([1, 2, 3]));
    expect(requests.single.url.path, '/api/v3/files/doc_a');
    await expectLater(repo.download('doc_gone'), throwsA(isA<GeneratedFileGone>()));
  });

  test('download: any other refusal is an AuraApiError', () async {
    final container = containerWith((request) async => http.Response('{"error":"boom"}', 500));
    await expectLater(
      container.read(generatedFilesRepositoryProvider).download('doc_a'),
      throwsA(isA<AuraApiError>()),
    );
  });

  test('preview: the PNG, or null when the file has none', () async {
    final container = containerWith((request) async => request.url.path == '/api/v3/files/doc_a/preview'
        ? http.Response.bytes([9], 200, headers: {'content-type': 'image/png'})
        : http.Response('', 404));
    final repo = container.read(generatedFilesRepositoryProvider);
    expect(await repo.preview('doc_a'), Uint8List.fromList([9]));
    expect(await repo.preview('doc_b'), isNull);
  });

  test('delete sends DELETE; one already gone counts as deleted', () async {
    final container = containerWith((request) async => http.Response('', request.url.path.endsWith('doc_b') ? 404 : 204));
    final repo = container.read(generatedFilesRepositoryProvider);
    await repo.delete('doc_a');
    await repo.delete('doc_b');
    expect(requests.map((r) => r.method), ['DELETE', 'DELETE']);
  });

  test('report posts the reason, cut at 500 characters', () async {
    final container = containerWith((request) async => http.Response('', 202));
    await container.read(generatedFilesRepositoryProvider).report('doc_a', reason: '  ${'x' * 600}  ');
    final request = requests.single;
    expect(request.method, 'POST');
    expect(request.url.path, '/api/v3/files/doc_a/report');
    expect((jsonDecode(request.body) as Map)['reason'], hasLength(500));
  });

  test('capabilities read generated_media; an older gateway has none', () async {
    var status = 200;
    final container = containerWith((request) async => http.Response(
          jsonEncode({'generated_media': {'files': true, 'images': true, 'code_files': false, 'videos': false, 'max_file_bytes': 1}}),
          status,
        ));
    final repo = container.read(generatedFilesRepositoryProvider);
    expect((await repo.capabilities()).images, isTrue);
    status = 404;
    expect((await repo.capabilities()).images, isFalse);
  });
}
