import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http/http.dart' as http;

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/idempotency.dart';
import 'package:aura_client/core/security/device_validation_service.dart';
import 'package:aura_client/core/workspaces/active_workspace.dart';

/// Files attached to one chat and kept in its context (ADR-082): every later answer in the chat
/// reads them, until the person removes them or deletes the chat. Only the text is kept on the
/// server; the app never stores the file either.

/// How a file reaches an answer right now: whole, as its opening plus the parts that match, or
/// not at all because the chat's room for files is full.
enum ChatFileMode { whole, parts, leftOut, unknown }

ChatFileMode chatFileModeFrom(Object? raw) => switch (raw) {
      'whole' => ChatFileMode.whole,
      'parts' => ChatFileMode.parts,
      'left_out' => ChatFileMode.leftOut,
      _ => ChatFileMode.unknown,
    };

@immutable
class ChatFile {
  final String id;
  final String name;
  final String kind;
  final int bytes;
  final String status;
  final ChatFileMode mode;
  final bool inKnowledge;

  const ChatFile({
    required this.id,
    required this.name,
    this.kind = '',
    this.bytes = 0,
    this.status = 'read',
    this.mode = ChatFileMode.unknown,
    this.inKnowledge = false,
  });

  factory ChatFile.fromJson(Map<String, dynamic> json) => ChatFile(
        id: json['id']?.toString() ?? '',
        name: json['name']?.toString() ?? '',
        kind: json['kind']?.toString() ?? '',
        bytes: (json['bytes'] as num?)?.toInt() ?? 0,
        status: json['status']?.toString() ?? 'read',
        mode: chatFileModeFrom(json['mode']),
        inKnowledge: json['in_knowledge'] == true,
      );

  bool get isImageDescription => kind == 'image';
}

/// What the chat holds and how full its room for files is.
@immutable
class ChatFilesListing {
  final List<ChatFile> files;
  final double usedShare;
  final int maxFiles;

  /// Names of files being read right now (client side only), shown as chips above the box.
  final List<String> uploading;

  const ChatFilesListing({
    this.files = const [],
    this.usedShare = 0,
    this.maxFiles = 0,
    this.uploading = const [],
  });

  static const empty = ChatFilesListing();

  factory ChatFilesListing.fromJson(Map<String, dynamic> json, {int? fallbackMax}) {
    final room = json['room'];
    return ChatFilesListing(
      files: json['files'] is List
          ? (json['files'] as List)
              .whereType<Map>()
              .map((f) => ChatFile.fromJson(Map<String, dynamic>.from(f)))
              .toList()
          : const [],
      usedShare: room is Map ? ((room['used_share'] as num?)?.toDouble() ?? 0) : 0,
      maxFiles: (json['max_files'] as num?)?.toInt() ?? fallbackMax ?? 0,
    );
  }

  bool get isFull => maxFiles > 0 && files.length >= maxFiles;

  ChatFilesListing copyWith({List<ChatFile>? files, double? usedShare, int? maxFiles, List<String>? uploading}) =>
      ChatFilesListing(
        files: files ?? this.files,
        usedShare: usedShare ?? this.usedShare,
        maxFiles: maxFiles ?? this.maxFiles,
        uploading: uploading ?? this.uploading,
      );
}

/// What `GET /capabilities` says about chat files. [ChatFilesCapabilities.off] for a server
/// that does not say, so an older gateway keeps today's "Add to Knowledge" menu.
@immutable
class ChatFilesCapabilities {
  final bool enabled;
  final int maxFileBytes;
  final int maxFiles;

  const ChatFilesCapabilities({required this.enabled, this.maxFileBytes = 0, this.maxFiles = 0});

  static const off = ChatFilesCapabilities(enabled: false);

  factory ChatFilesCapabilities.fromCapabilities(Map<String, dynamic> json) {
    final block = json['chat_files'];
    if (block is! Map) return off;
    return ChatFilesCapabilities(
      enabled: block['enabled'] == true,
      maxFileBytes: (block['max_file_bytes'] as num?)?.toInt() ?? 0,
      maxFiles: (block['max_files'] as num?)?.toInt() ?? 0,
    );
  }
}

/// Thin client for `/api/v3/chats/{chat}/files`.
class ChatFilesClient {
  ChatFilesClient(this._ref);

  final Ref _ref;

  String _path(String chat) => '/api/v3/chats/${Uri.encodeComponent(chat)}/files';

  Future<ChatFilesCapabilities> capabilities() async {
    final decoded = await _ref.read(auraApiClientProvider).json(method: 'GET', path: '/api/v3/capabilities');
    return ChatFilesCapabilities.fromCapabilities(decoded);
  }

  Future<ChatFilesListing> list(String chat) async =>
      ChatFilesListing.fromJson(await _ref.read(auraApiClientProvider).json(method: 'GET', path: _path(chat)));

  Future<ChatFilesListing> remove(String chat, String fileId) async => ChatFilesListing.fromJson(
        await _ref.read(auraApiClientProvider).json(
              method: 'DELETE',
              path: '/api/v3/chats/${Uri.encodeComponent(chat)}/files/${Uri.encodeComponent(fileId)}',
            ),
      );

  Future<ChatFile> saveToKnowledge(String chat, String fileId) async {
    final decoded = await _ref.read(auraApiClientProvider).json(
          method: 'POST',
          path: '/api/v3/chats/${Uri.encodeComponent(chat)}/files/${Uri.encodeComponent(fileId)}/knowledge',
        );
    final file = decoded['file'];
    return ChatFile.fromJson(file is Map ? Map<String, dynamic>.from(file) : const {});
  }

  /// Uploads one file. Throws [AuraApiError] with the server's reason (413 too large, 402 the
  /// chat is full, 422 no text could be read).
  Future<ChatFilesListing> attach(String chat, String name, Uint8List bytes) async {
    final tokens = _ref.read(tokenManagerProvider);
    final backend = _ref.read(backendUrlProvider);
    final idempotencyKey = newIdempotencyKey();
    final client = http.Client();
    Future<http.StreamedResponse> send() async {
      final token = await tokens.getValidAccessToken();
      final request = http.MultipartRequest('POST', Uri.parse('$backend${_path(chat)}'))
        ..files.add(http.MultipartFile.fromBytes('file', bytes, filename: name));
      if (token != null) request.headers['Authorization'] = 'Bearer $token';
      request.headers[idempotencyKeyHeader] = idempotencyKey;
      request.headers.addAll(await workspaceHeaders(_ref));
      request.headers.addAll(await DeviceValidationService.getAttestationHeaders(backendUrl: backend));
      return client.send(request);
    }

    Future<http.Response> exchange() async {
      var streamed = await send();
      if (streamed.statusCode == 401) {
        tokens.invalidateAccessToken();
        await streamed.stream.drain<void>();
        streamed = await send();
      }
      return http.Response.fromStream(streamed);
    }

    try {
      final response = await exchange().timeout(const Duration(minutes: 5));
      if (response.statusCode != 201) {
        throw AuraApiError.fromResponse(statusCode: response.statusCode, body: response.body);
      }
      final decoded = jsonDecode(response.body);
      return ChatFilesListing.fromJson(decoded is Map<String, dynamic> ? decoded : const {});
    } finally {
      client.close();
    }
  }
}

final chatFilesClientProvider = Provider<ChatFilesClient>((ref) => ChatFilesClient(ref));

/// Whether this server keeps files in a chat. Kept for the session once answered; a failed
/// check counts as off (the menu then offers Knowledge, as before) and is asked again next time.
final chatFilesCapabilitiesProvider = FutureProvider.autoDispose<ChatFilesCapabilities>((ref) async {
  try {
    final capabilities = await ref.read(chatFilesClientProvider).capabilities();
    ref.keepAlive();
    return capabilities;
  } catch (_) {
    return ChatFilesCapabilities.off;
  }
}, retry: (_, _) => null);

/// Why an attach did not happen, for the composer to word.
enum ChatFileAttachFailure { tooLarge, chatFull, unreadable, storageFull, other }

ChatFileAttachFailure chatFileFailureFrom(Object error) {
  if (error is AuraApiError) {
    if (error.statusCode == 413) return ChatFileAttachFailure.tooLarge;
    if (error.statusCode == 402) {
      return const {'storage', 'over_storage'}.contains(error.details['limit'])
          ? ChatFileAttachFailure.storageFull
          : ChatFileAttachFailure.chatFull;
    }
    if (error.statusCode == 422 && error.details['reason'] == 'chat_file_unreadable') {
      return ChatFileAttachFailure.unreadable;
    }
  }
  return ChatFileAttachFailure.other;
}

/// The files of one chat, read from the server and kept current by the actions below.
class ChatFilesNotifier extends AsyncNotifier<ChatFilesListing> {
  ChatFilesNotifier(this.chatId);

  final String chatId;

  @override
  Future<ChatFilesListing> build() async {
    final caps = await ref.watch(chatFilesCapabilitiesProvider.future);
    if (!caps.enabled) return ChatFilesListing.empty;
    try {
      return await ref.read(chatFilesClientProvider).list(chatId);
    } catch (_) {
      // A chat that has never had a file, or a list that failed: show none rather than an error.
      return ChatFilesListing(maxFiles: caps.maxFiles);
    }
  }

  ChatFilesListing get _current => state.value ?? ChatFilesListing.empty;

  /// Attaches one file; returns why it failed, or null when attached.
  Future<ChatFileAttachFailure?> attach(String name, Uint8List bytes) async {
    state = AsyncData(_current.copyWith(uploading: [..._current.uploading, name]));
    try {
      final listing = await ref.read(chatFilesClientProvider).attach(chatId, name, bytes);
      state = AsyncData(listing.copyWith(uploading: _withoutOne(_current.uploading, name)));
      return null;
    } catch (error) {
      state = AsyncData(_current.copyWith(uploading: _withoutOne(_current.uploading, name)));
      return chatFileFailureFrom(error);
    }
  }

  Future<bool> remove(String fileId) async {
    try {
      final listing = await ref.read(chatFilesClientProvider).remove(chatId, fileId);
      state = AsyncData(listing.copyWith(maxFiles: _current.maxFiles, uploading: _current.uploading));
      return true;
    } catch (_) {
      return false;
    }
  }

  Future<bool> saveToKnowledge(String fileId) async {
    try {
      await ref.read(chatFilesClientProvider).saveToKnowledge(chatId, fileId);
      state = AsyncData(_current.copyWith(
        files: [
          for (final f in _current.files)
            f.id == fileId
                ? ChatFile(
                    id: f.id, name: f.name, kind: f.kind, bytes: f.bytes, status: f.status, mode: f.mode,
                    inKnowledge: true)
                : f,
        ],
      ));
      return true;
    } catch (_) {
      return false;
    }
  }

  /// Read again from the server, after a turn that may have kept an image description.
  Future<void> refresh() async {
    if (ref.read(chatFilesCapabilitiesProvider).value?.enabled != true) return;
    try {
      final listing = await ref.read(chatFilesClientProvider).list(chatId);
      state = AsyncData(listing.copyWith(uploading: _current.uploading));
    } catch (_) {}
  }

  static List<String> _withoutOne(List<String> names, String name) {
    final next = [...names];
    next.remove(name);
    return next;
  }
}

final chatFilesProvider =
    AsyncNotifierProvider.family<ChatFilesNotifier, ChatFilesListing, String>(ChatFilesNotifier.new);
