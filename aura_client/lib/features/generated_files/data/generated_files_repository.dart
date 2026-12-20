import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http/http.dart' as http;

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

import 'generated_file.dart';

/// The file is gone: the person deleted it, or it passed its plan's keep time (404).
class GeneratedFileGone implements Exception {
  const GeneratedFileGone();

  @override
  String toString() => 'GeneratedFileGone';
}

/// Thin client for the person's made files (`/api/v3/files`, ADR-084). Same JWT, attestation and
/// correlation headers as every other v3 client, through [AuraApiClient]. Another person's file
/// answers 404, so this client never tells "not yours" from "deleted".
class GeneratedFilesRepository {
  GeneratedFilesRepository(this._api);

  final AuraApiClient _api;

  /// How long a download may take: a made video is at most 10 MB.
  static const downloadTimeout = Duration(seconds: 120);

  /// `GET /api/v3/files`: newest first, [limit] at a time. [kind] narrows to one kind; [before] is
  /// the previous page's `next_cursor`.
  Future<GeneratedFilesPage> list({String? kind, String? before, int limit = 50}) async {
    final query = <String, String>{
      'limit': '$limit',
      'before': ?before,
      'kind': ?kind,
    };
    final decoded = await _api.json(
      method: 'GET',
      path: Uri(path: '/api/v3/files', queryParameters: query).toString(),
    );
    return GeneratedFilesPage.fromJson(decoded);
  }

  /// `GET /api/v3/files/{id}`: the file's bytes. Throws [GeneratedFileGone] on 404 and
  /// [AuraApiError] for any other refusal.
  Future<Uint8List> download(String id) async {
    final response = await _api.request(
      method: 'GET',
      path: '/api/v3/files/${Uri.encodeComponent(id)}',
      timeout: downloadTimeout,
    );
    if (response.statusCode == 404) throw const GeneratedFileGone();
    _check(response);
    return response.bodyBytes;
  }

  /// `GET /api/v3/files/{id}/preview`: a PNG of at most 512 px, or null when the file has none.
  Future<Uint8List?> preview(String id) async {
    final response = await _api.request(method: 'GET', path: '/api/v3/files/${Uri.encodeComponent(id)}/preview');
    if (response.statusCode == 404) return null;
    _check(response);
    return response.bodyBytes;
  }

  /// `DELETE /api/v3/files/{id}`. A file already gone counts as deleted.
  Future<void> delete(String id) async {
    final response = await _api.request(method: 'DELETE', path: '/api/v3/files/${Uri.encodeComponent(id)}');
    if (response.statusCode == 404) return;
    _check(response);
  }

  /// `POST /api/v3/files/{id}/report` with an optional reason (cut at 500 characters). Throws
  /// [GeneratedFileGone] on 404.
  Future<void> report(String id, {String? reason}) async {
    final trimmed = reason?.trim() ?? '';
    final response = await _api.request(
      method: 'POST',
      path: '/api/v3/files/${Uri.encodeComponent(id)}/report',
      body: {'reason': trimmed.length > 500 ? trimmed.substring(0, 500) : trimmed},
    );
    if (response.statusCode == 404) throw const GeneratedFileGone();
    _check(response);
  }

  /// `generated_media` of `GET /api/v3/capabilities`; [GeneratedMediaCapabilities.off] from an older
  /// gateway without the route.
  Future<GeneratedMediaCapabilities> capabilities() async {
    final response = await _api.request(method: 'GET', path: '/api/v3/capabilities', timeout: const Duration(seconds: 10));
    if (response.statusCode == 404) return GeneratedMediaCapabilities.off;
    _check(response);
    final decoded = jsonDecode(response.body);
    return decoded is Map
        ? GeneratedMediaCapabilities.fromCapabilities(decoded.map((k, v) => MapEntry(k.toString(), v)))
        : GeneratedMediaCapabilities.off;
  }

  static void _check(http.Response response) {
    if (response.statusCode >= 200 && response.statusCode < 300) return;
    throw AuraApiError.fromResponse(
      statusCode: response.statusCode,
      body: response.body,
      retryAfterHeader: response.headers['retry-after'],
      correlationId: response.headers['x-correlation-id'],
    );
  }
}

final generatedFilesRepositoryProvider = Provider<GeneratedFilesRepository>(
  (ref) => GeneratedFilesRepository(ref.read(auraApiClientProvider)),
);

/// What the server says it can make. Kept for the session once asked; a failed check reads as
/// "off" (the + menu then simply does not offer "Create image") and is asked again next time.
final generatedMediaCapabilitiesProvider = FutureProvider.autoDispose<GeneratedMediaCapabilities>((ref) async {
  try {
    final capabilities = await ref.read(generatedFilesRepositoryProvider).capabilities();
    ref.keepAlive();
    return capabilities;
  } catch (_) {
    return GeneratedMediaCapabilities.off;
  }
});

/// A file's preview picture, fetched once per session; null when it has none or it is gone.
final generatedFilePreviewProvider = FutureProvider.family<Uint8List?, String>((ref, id) async {
  try {
    return await ref.read(generatedFilesRepositoryProvider).preview(id);
  } on GeneratedFileGone {
    return null;
  }
});

/// A file's whole bytes, for the image full view. Kept while something shows it.
final generatedFileBytesProvider = FutureProvider.autoDispose.family<Uint8List, String>(
  (ref, id) => ref.read(generatedFilesRepositoryProvider).download(id),
  retry: (_, _) => null,
);

/// Files the person deleted, or found gone, in this session: their cards say so instead of offering
/// a download that would fail.
class GoneGeneratedFiles extends Notifier<Set<String>> {
  @override
  Set<String> build() => const {};

  void mark(String id) {
    if (state.contains(id)) return;
    state = {...state, id};
  }
}

final goneGeneratedFilesProvider = NotifierProvider<GoneGeneratedFiles, Set<String>>(GoneGeneratedFiles.new);
