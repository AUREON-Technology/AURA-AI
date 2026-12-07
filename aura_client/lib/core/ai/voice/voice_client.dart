import 'dart:convert';

import 'package:aura_client/core/platform/client_language.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart' show isUnreachableBackendError;
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http/http.dart' as http;

import '../../auth/token_manager.dart';
import '../../config/backend_url_provider.dart';
import '../../network/aura_api_error.dart';
import '../../security/device_validation_service.dart';
import 'speech_text.dart';
import 'voice_task.dart';

/// Outcome of `POST /api/v3/voice/speak`. [audio] is WAV bytes on success;
/// [errorMessage] is a short, user-facing reason on failure.
class VoiceSpeakResult {
  const VoiceSpeakResult._({this.audio, this.errorMessage});

  factory VoiceSpeakResult.success(Uint8List audio) =>
      VoiceSpeakResult._(audio: audio);

  factory VoiceSpeakResult.failure(String errorMessage) =>
      VoiceSpeakResult._(errorMessage: errorMessage);

  final Uint8List? audio;
  final String? errorMessage;

  bool get ok => audio != null && audio!.isNotEmpty;
}

/// Client for the v3 voice APIs (`/api/v3/voice/*`, Phase F2). Both endpoints keep inference on
/// our own infrastructure -- `transcribe` calls the server's self-hosted `faster-whisper` engine,
/// `speak` calls its self-hosted Piper (espeak-ng fallback) engine -- so this class never
/// touches a hosted vendor API, matching the same self-hosting guarantee [KnowledgeCenter]
/// and the chat client already hold to.
class VoiceClient {
  final Ref _ref;
  final http.Client? _http;
  final Duration transcribeTimeout;
  VoiceClient(
    this._ref, {
    http.Client? httpClient,
    this.transcribeTimeout = defaultTranscribeTimeout,
  }) : _http = httpClient;

  /// Upload plus a self-hosted Whisper pass on CPU; generous, but bounded so a stalled server
  /// cannot leave the recorder spinner up forever (INT-017).
  static const defaultTranscribeTimeout = Duration(seconds: 90);

  String get _backendUrl => '${_ref.read(backendUrlProvider)}/api/v3/voice';

  Future<Map<String, String>> _headers(String? token) async {
    final headers = <String, String>{};
    if (token != null) headers['Authorization'] = 'Bearer $token';
    headers.addAll(
      await DeviceValidationService.getAttestationHeaders(
        backendUrl: _ref.read(backendUrlProvider),
      ),
    );
    return headers;
  }

  /// Sends a recorded voice note and returns the transcript, or `null` on any failure --
  /// callers treat a `null` result as "nothing to insert" rather than surfacing raw errors for
  /// what is, at worst, a failed convenience feature.
  ///
  /// [language] is the code the note is spoken in (`en`, `ar`): the user's voice language.
  /// Omitted, the app's display language stands in for it.
  Future<String?> transcribe(
    List<int> audioBytes, {
    String filename = 'voice.wav',
    String? language,
  }) async {
    final tokens = _ref.read(tokenManagerProvider);
    Future<http.StreamedResponse> send() async {
      final token = await tokens.getValidAccessToken();
      final uri = Uri.parse("$_backendUrl/transcribe");
      final request = http.MultipartRequest('POST', uri)
        ..files.add(http.MultipartFile.fromBytes('file', audioBytes, filename: filename));
      // Arabic is the only hint sent: for an Arabic voice language (the live screen's toggle,
      // passed as [language]) or, when none is given, an Arabic app. Otherwise the model detects
      // the language itself, so Arabic spoken into an English app still transcribes. Servers
      // that predate the field ignore it (docs/plans/arabic-language_plan.md, stage 4).
      final spoken = language ?? ClientLanguage.current();
      if (spoken == 'ar') request.fields['language'] = 'ar';
      request.headers.addAll(await _headers(token));
      final client = _http;
      return client != null ? client.send(request) : http.Client().send(request);
    }

    Future<http.Response> exchange() async {
      var streamed = await send();
      if (streamed.statusCode == 401) {
        tokens.invalidateAccessToken();
        streamed = await send();
      }
      return http.Response.fromStream(streamed);
    }

    try {
      final response = await exchange().timeout(transcribeTimeout);
      if (response.statusCode < 200 || response.statusCode >= 300) return null;
      final parsed = jsonDecode(response.body);
      if (parsed is! Map<String, dynamic>) return null;
      final text = parsed['text']?.toString();
      return (text == null || text.trim().isEmpty) ? null : text;
    } catch (e) {
      debugPrint("[VoiceClient] transcribe failed: $e");
      return null;
    }
  }

  /// `POST /api/v3/voice/task` with a typed or already-transcribed request: the structured task the
  /// server read out of [text], **never started** (`started` is always false) and safe to ask again
  /// with more text -- the route keeps nothing between calls. [language] is the optional `en`/`ar`
  /// hint; left out, the server reads the language from the text's script. [refine] lets the server
  /// use a model to tidy the extraction (it falls back to its deterministic reading either way).
  ///
  /// Sent as a url-encoded form (the route takes `file` or `text` as form fields), through the same
  /// token and device-attestation headers as the other voice calls. Throws [AuraApiError] for every
  /// refusal (422 for empty or over-long text, 429 when over the voice rate limit, 413 for an
  /// over-size body) and when the server cannot be reached.
  Future<VoiceTaskDraft> extractTask(String text, {String? language, bool refine = true}) async {
    final tokens = _ref.read(tokenManagerProvider);
    Future<http.Response> send() async {
      final token = await tokens.getValidAccessToken();
      final request = http.Request('POST', Uri.parse('$_backendUrl/task'))
        ..bodyFields = {
          'text': text,
          if (language != null && language.trim().isNotEmpty) 'language': language.trim(),
          'refine': refine ? 'true' : 'false',
        };
      request.headers.addAll(await _headers(token));
      final ownClient = _http == null;
      final client = _http ?? http.Client();
      try {
        return await http.Response.fromStream(await client.send(request));
      } finally {
        if (ownClient) client.close();
      }
    }

    try {
      var response = await send().timeout(extractTaskTimeout);
      if (response.statusCode == 401) {
        tokens.invalidateAccessToken();
        response = await send().timeout(extractTaskTimeout);
      }
      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw AuraApiError.fromResponse(
          statusCode: response.statusCode,
          body: response.body,
          retryAfterHeader: response.headers['retry-after'],
          correlationId: response.headers['x-correlation-id'],
        );
      }
      final parsed = VoiceTaskDraft.tryParse(jsonDecode(utf8.decode(response.bodyBytes)));
      if (parsed == null) {
        throw const AuraApiError(error: 'bad_response', message: 'bad_response', retryable: false);
      }
      return parsed;
    } on AuraApiError {
      rethrow;
    } catch (e) {
      if (isUnreachableBackendError(e)) throw AuraApiError.unreachable(e);
      throw AuraApiError.client(e);
    }
  }

  /// A refinement may call the model, which on the CPU-only deployment is slow; bounded so a stalled
  /// server cannot leave the screen waiting for ever.
  static const extractTaskTimeout = Duration(seconds: 90);

  /// Synthesizes a reply to WAV bytes for playback.
  Future<VoiceSpeakResult> speak(String text, {String? voice}) async {
    final spoken = prepareSpeechText(text);
    if (spoken.isEmpty) {
      return VoiceSpeakResult.failure(currentL10n.voiceClientNothingToRead);
    }

    final tokens = _ref.read(tokenManagerProvider);
    Future<http.Response> send() async {
      final token = await tokens.getValidAccessToken();
      final uri = Uri.parse("$_backendUrl/speak");
      final headers = await _headers(token);
      headers['Content-Type'] = 'application/json';
      final payload = jsonEncode({'text': spoken, 'voice': ?voice});
      final client = _http;
      final sent = client != null
          ? client.post(uri, headers: headers, body: payload)
          : http.post(uri, headers: headers, body: payload);
      return sent.timeout(const Duration(seconds: 30));
    }

    try {
      var response = await send();
      if (response.statusCode == 401) {
        tokens.invalidateAccessToken();
        response = await send();
      }
      if (response.statusCode < 200 || response.statusCode >= 300) {
        debugPrint(
          "[VoiceClient] speak failed: ${response.statusCode} ${response.body}",
        );
        return VoiceSpeakResult.failure(
          _speakFailureMessage(response.statusCode, response.body),
        );
      }
      final audio = response.bodyBytes;
      if (audio.isEmpty) {
        debugPrint("[VoiceClient] speak returned an empty body");
        return VoiceSpeakResult.failure(currentL10n.voiceClientSpeechFailed);
      }
      return VoiceSpeakResult.success(audio);
    } catch (e) {
      debugPrint("[VoiceClient] speak failed: $e");
      return VoiceSpeakResult.failure(currentL10n.voiceClientUnreachable);
    }
  }

  static String _speakFailureMessage(int statusCode, String body) {
    return switch (statusCode) {
      401 => currentL10n.voiceClientSignInAgain,
      404 => currentL10n.voiceClientSpeakNotAvailable,
      422 => _speak422Message(body),
      429 => currentL10n.voiceClientRateLimited,
      503 => currentL10n.voiceClientNoSpeechEngine,
      _ => currentL10n.voiceClientSpeechFailed,
    };
  }

  /// The gateway sends 422 for two different things (INT-022): the engine produced no audio
  /// (`ValidationError("text contains nothing speakable")`, an `{error, message}` envelope),
  /// or the text failed request validation (FastAPI's `{detail: [{type: ...}]}`), of which
  /// only `string_too_long` means "too long".
  static String _speak422Message(String body) {
    try {
      final decoded = jsonDecode(body);
      if (decoded is Map && decoded['detail'] is List) {
        final tooLong = (decoded['detail'] as List)
            .whereType<Map>()
            .any((e) => e['type']?.toString() == 'string_too_long');
        if (tooLong) return currentL10n.voiceClientReplyTooLong;
      }
    } catch (_) {
      // Not JSON; fall through to the envelope parser, which never throws.
    }
    final error = AuraApiError.fromResponse(statusCode: 422, body: body);
    if (error.message.toLowerCase().contains('speakable')) {
      return currentL10n.voiceClientNothingSpeakable;
    }
    return currentL10n.voiceClientCouldNotRead;
  }
}

final voiceClientProvider = Provider<VoiceClient>((ref) {
  return VoiceClient(ref);
});
