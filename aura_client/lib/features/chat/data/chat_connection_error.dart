import 'dart:async';

import 'package:http/http.dart' as http;
import 'package:intl/intl.dart';

import '../../../core/network/aura_failure.dart';
import '../../../l10n/generated/app_localizations.dart';
import '../../../l10n/generated/app_localizations_en.dart';

/// Prefix stored on assistant rows when no backend path could serve the turn.
/// The chat UI uses this to show the Retry card.
const kChatConnectionErrorPrefix = 'Connection Error';

const kChatConnectionErrorMessage =
    'Connection Error: Failed to retrieve response from active AI agent.';

/// What follows the prefix on the row of a turn refused because every provider that could answer was
/// at its request limit or today's budget (`details.reason: limit_reached`), before the UTC moment
/// one is free again. It keeps [kChatConnectionErrorPrefix], so an app without the limit card
/// (the row syncs to every device) still shows its Retry card.
const _kChatLimitMarker = '$kChatConnectionErrorPrefix: limit_reached';

/// The row text for a turn that failed with server error [code]. A machine code, never server prose:
/// the bubble has its own words for it.
String chatConnectionErrorText(String? code, [Object? details]) {
  if (details is Map && details['reason'] == 'limit_reached') {
    final at = _utc(details['retry_at']);
    return at == null ? _kChatLimitMarker : '$_kChatLimitMarker@${at.toIso8601String()}';
  }
  return code == null || code.isEmpty ? kChatConnectionErrorMessage : '$kChatConnectionErrorPrefix: $code';
}

bool isChatLimitText(String text) => text.startsWith(_kChatLimitMarker);

/// When a provider is free again, from a row [isChatLimitText] accepts; null when it does not say.
DateTime? chatLimitRetryAt(String text) =>
    text.length > _kChatLimitMarker.length ? _utc(text.substring(_kChatLimitMarker.length + 1)) : null;

/// The contract says UTC. Dart parses any offset into a UTC DateTime, so a non-UTC result means the
/// timestamp had none: read it as UTC, not as this device's local time.
DateTime? _utc(Object? raw) {
  final at = raw is String ? DateTime.tryParse(raw) : null;
  if (at == null || at.isUtc) return at;
  return DateTime.utc(at.year, at.month, at.day, at.hour, at.minute, at.second, at.millisecond, at.microsecond);
}

/// Assistant-row text for a turn the backend refused for its content class
/// (`capability_unavailable`). Deliberately does not start with
/// [kChatConnectionErrorPrefix], so the transcript shows no Retry card.
/// Stored as the row's text and matched by `message_bubble.dart`, which shows the localized
/// `chatFeatureUnavailableNotice` in its place; so it is a fixed marker, never translated (a
/// row saved while the app was in Arabic must still match after switching to English).
const kChatFeatureUnavailableText = "This needs a feature that isn't available yet. "
    'AURA can answer plain questions right now. Answers that use your memory, '
    'documents, tools or images are coming soon.';

/// Assistant-row text for an answer the output guard withheld after it had streamed
/// (`safety_violation`, `post_hoc`). Replaces the streamed text rather than keeping it: the
/// guard exists to keep that content off the screen and out of the synced transcript.
/// Deliberately without [kChatConnectionErrorPrefix]: retrying is not the remedy.
const kChatWithheldText = 'This response was withheld by a safety check.';

/// Assistant-row text for an approval the server no longer accepts (`confirmation_invalid`:
/// expired, already used or unknown; G-14b). No Retry card: retrying would resend the original
/// message as a new turn. Shown as the localized `chatApprovalExpiredNotice`.
const kChatApprovalExpiredText = 'This approval expired. Ask again.';

/// Assistant-row text when an approval is refused as no longer valid because it was already used:
/// the server released the calls to run, and the answer to that earlier approval never arrived
/// (the app was backgrounded, the network dropped). Audit E7: "expired, ask again" invited asking
/// twice for an action that had already run. Shown as the localized `chatApprovalAlreadyUsedNotice`.
const kChatApprovalAlreadyUsedText =
    'This was already approved and has run; its answer was cut off. Check the result before asking again.';

/// Assistant-row text for a request a guard refused before anything was generated.
const kChatBlockedText = 'AURA did not answer this request: it was stopped by a safety check.';

/// Prefix stored on assistant rows for a turn the workspace's plan refused (HTTP 402
/// `plan_limit`, SaaS P1-C/F2). The bubble shows the plain sentence and a "See plans" action;
/// deliberately without [kChatConnectionErrorPrefix]: retrying reaches the same limit.
const kChatPlanLimitPrefix = 'Plan limit';

bool isChatPlanLimitText(String text) => text.startsWith('$kChatPlanLimitPrefix: ');

/// The row text for a plan-limit refusal, in [AuraFailure]'s words for it.
String chatPlanLimitText(Object error) {
  final failure = AuraFailure.from(error);
  return '$kChatPlanLimitPrefix: ${failure.title}. ${failure.message}';
}

// The transcript stores refusal rows as text and syncs them, like the constants above, so they
// are written in the app's one shipped language. The words live in app_en.arb all the same.
final _en = AppLocalizationsEn();

/// Assistant-row text for an Engineer turn refused with `consent_required` (D-03). Not a
/// connection error, so no Retry card: the consent sheet is the remedy, and agreeing resends.
final String kChatEngineerConsentNeededText = _en.engineerConsentNeededNotice;

/// Assistant-row text for a turn whose chosen model needs the person's confirmation to receive the
/// chat's content (`model_override_required`), and for one whose chosen model cannot answer
/// (`model_unavailable`). Nothing was sent to any other model; the dialog that follows is the remedy,
/// so neither gets a Retry card.
final String kChatModelOverrideNeededText = _en.chatModelOverrideNeededNotice;
final String kChatModelUnavailableText = _en.chatModelUnavailableNotice;

/// What the row of a turn refused by the model the person chose says beyond its sentence, so the chat
/// can show a card with a way on. It is the last part of the row's text ([toText]): the row syncs to
/// every device, and an app without the card still shows the sentence.
class ChatModelRefusal {
  const ChatModelRefusal({required this.reason, required this.provider, required this.name, this.retryAt});

  /// The server's reason: `limit_reached`, `not_offered`, `circuit_open`, ...; [private] for a chat
  /// whose content the model may not read.
  final String reason;

  /// The catalog id the person chose, and what they saw it called.
  final String provider;
  final String name;

  /// For `limit_reached`: when the model can answer again.
  final DateTime? retryAt;

  static const private = 'private_content';
  static const _dot = ' \u00b7 ';
  static final _suffix = RegExp(r' \[([a-z0-9_]+) \u00b7 ([^\[\]]*?) \u00b7 ([^\[\]]*?)(?: \u00b7 (\d[^\[\] ]*))?\]$');

  /// From a refusal's `details`, which carry only ids and labels, never content.
  factory ChatModelRefusal.from({
    required bool needsConfirmation,
    required String provider,
    String? name,
    Object? details,
  }) {
    final map = details is Map ? details : const {};
    String? text(String key) => map[key] is String && (map[key] as String).isNotEmpty ? map[key] as String : null;
    final id = text('provider') ?? provider;
    return ChatModelRefusal(
      reason: needsConfirmation ? private : text('reason') ?? 'unavailable',
      provider: id,
      name: name ?? id,
      retryAt: _utc(map['retry_at']),
    );
  }

  /// The refusal [content] holds, or null for any other row (an older app's row has only the sentence).
  static ChatModelRefusal? parse(String content) {
    if (!_isModelRefusal(content)) return null;
    final match = _suffix.firstMatch(content);
    if (match == null) return null;
    return ChatModelRefusal(
      reason: match[1]!, provider: match[2]!, name: match[3]!, retryAt: _utc(match[4]),
    );
  }

  String toText() {
    String clean(String value) => value.replaceAll(RegExp(r'[\[\]\u00b7]'), ' ').trim();
    final parts = [clean(reason), clean(provider), clean(name), if (retryAt != null) retryAt!.toIso8601String()];
    final sentence = reason == private ? _en.chatModelOverrideRefusedNotice : kChatModelUnavailableText;
    return '$sentence [${parts.join(_dot)}]';
  }
}

bool _isModelRefusal(String content) =>
    content.startsWith(kChatModelUnavailableText) || content.startsWith(_en.chatModelOverrideRefusedNotice);

/// Assistant-row text for an Engineer turn refused with `user_quota_exhausted` (D-05), naming
/// the reset moment from `details.reset_at` in this device's local time. No Retry card: the
/// same turn is refused until then.
String engineerLimitReachedText(Object? details, {DateTime? now}) {
  final reset = _utc(details is Map ? details['reset_at'] : null);
  if (reset == null) return _en.engineerLimitReachedNoTime;
  return _en.engineerLimitReached(formatLimitReset(reset.toLocal(), now: now ?? DateTime.now()));
}

/// "1:00 AM" when [local] falls on [now]'s day, "Wed 1:00 AM" otherwise. Always formatted in
/// English, like the row it goes into, whatever language the app is showing.
String formatLimitReset(DateTime local, {required DateTime now}) {
  final sameDay = local.year == now.year && local.month == now.month && local.day == now.day;
  return sameDay ? DateFormat.jm('en_US').format(local) : DateFormat('EEE', 'en_US').add_jm().format(local);
}

/// Assistant-row text for a turn refused with `capability_unavailable` (audit E1/C4). The
/// server's `details.data_classification` says why: a `sensitive` turn (every Engineer turn, and
/// any turn carrying documents, memories or tool output) has no model allowed to receive it, which
/// the generic "coming soon" notice misdescribed. Anything else keeps [kChatFeatureUnavailableText].
String chatUnavailableText(Object? details, {String? agentId}) {
  final classification = details is Map ? details['data_classification'] : null;
  if (classification != 'sensitive') return kChatFeatureUnavailableText;
  return agentId == 'engineer' ? _en.engineerUnavailableNotice : _en.chatPrivateContentUnavailableNotice;
}

/// Earlier wordings of the two notices above, still stored on older rows: they told the person to
/// turn features off without naming the cause. Matched so those rows show today's notice.
const _legacyEngineerUnavailableText =
    "The Engineer can't work on this server yet: it has no model that is allowed to handle your code. "
    'Ask whoever runs your AURA server to set one up.';
const _legacyPrivateContentUnavailableText =
    'This server has no model that may read private content, and this message used some (your '
    "documents, memories or a tool's results). Turn off Knowledge, Memory and Tools for it and ask again.";

/// The Engineer refusal rows above are stored in English (they are persisted and synced as the
/// turn's text); this is the same notice in the language on screen, or null when [content] is
/// not one of them. The limit row keeps its stored reset time and only rewraps it.
String? localizedEngineerRefusal(String content, AppLocalizations l10n) {
  if (content == kChatEngineerConsentNeededText) return l10n.engineerConsentNeededNotice;
  if (content == kChatModelOverrideNeededText) return l10n.chatModelOverrideNeededNotice;
  if (content.startsWith(kChatModelUnavailableText)) return l10n.chatModelUnavailableNotice;
  if (_isModelRefusal(content)) return l10n.chatModelOverrideRefusedNotice;
  if (content == _en.engineerUnavailableNotice || content == _legacyEngineerUnavailableText) {
    return l10n.engineerUnavailableNotice;
  }
  if (content == _en.chatPrivateContentUnavailableNotice || content == _legacyPrivateContentUnavailableText) {
    return l10n.chatPrivateContentUnavailableNotice;
  }
  if (content == _en.engineerLimitReachedNoTime) return l10n.engineerLimitReachedNoTime;
  const marker = '\u0000';
  final template = _en.engineerLimitReached(marker);
  final cut = template.indexOf(marker);
  final prefix = template.substring(0, cut);
  final suffix = template.substring(cut + marker.length);
  if (content.length > prefix.length + suffix.length &&
      content.startsWith(prefix) &&
      content.endsWith(suffix)) {
    return l10n.engineerLimitReached(content.substring(prefix.length, content.length - suffix.length));
  }
  return null;
}

bool isChatConnectionErrorText(String text) =>
    text.startsWith(kChatConnectionErrorPrefix);

/// True when [content] is the row of a turn that was refused or withheld, so it gave no answer.
/// Not [kChatApprovalAlreadyUsedText]: that turn ran, and only its answer was lost.
bool isChatRefusedText(String content) =>
    isChatPlanLimitText(content) ||
    content == kChatWithheldText ||
    content == kChatBlockedText ||
    content == kChatFeatureUnavailableText ||
    content == kChatApprovalExpiredText ||
    localizedEngineerRefusal(content, _en) != null;

/// True when [error] means the host was unreachable (socket, TLS handshake,
/// connect timeout, or an [http.ClientException] wrapping the same).
bool isUnreachableBackendError(Object error) {
  if (error is TimeoutException || error is http.ClientException) {
    return true;
  }
  return _messageLooksLikeUnreachable(error.toString());
}

bool _messageLooksLikeUnreachable(String raw) {
  final message = raw.toLowerCase();
  const markers = <String>[
    'socketexception',
    'clientexception',
    'handshakeexception',
    'tlsexception',
    'timeoutexception',
    'connection refused',
    'connection reset',
    'connection timed out',
    'failed host lookup',
    'network is unreachable',
    'no route to host',
    'software caused connection abort',
    'os error: connection',
  ];
  return markers.any(message.contains);
}
