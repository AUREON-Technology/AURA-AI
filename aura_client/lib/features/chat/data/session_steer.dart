/// Adding to a turn that is already running (ADR-059): the message goes to the server for one session,
/// and the turn reads it before its next step.
///
/// The server answers before the turn has read it, and a turn can end first. What says that a message
/// was taken is the `redirected` frame of the turn itself, naming the id this app gave the message;
/// `redirect_failed` names one the run would not take. [SteerReceipts] keeps both, so whoever holds the
/// message knows whether it still has to be sent.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';

/// The most a running turn takes in one message (`RedirectRequest.instruction`).
const kSteerMaxChars = 1000;

/// Sends a message to the turn running in one session, or stops one part of it.
class SteerClient {
  const SteerClient(this._api);

  final AuraApiClient _api;

  /// True when a running turn, here or on another of the server's workers, was given [text]. That is
  /// not yet "read": see [SteerReceipts].
  Future<bool> steer({required String sessionId, required String id, required String text}) async {
    final decoded = await _api.json(
      method: 'POST',
      path: '/api/v3/agents/redirect',
      body: {'instruction': text, 'session_id': sessionId, 'instruction_id': id},
    );
    final count = decoded['turns_redirected'];
    return decoded['redirected'] == true || (count is num && count > 0);
  }

  /// Stops the helper agent that does one part of the task running in [sessionId]; the others go on.
  /// How the part ended comes with the turn's own frames.
  Future<void> stopPart({required String sessionId, required String stepId}) => _api.json(
        method: 'POST',
        path: '/api/v3/agents/stop-part',
        body: {'step_id': stepId, 'session_id': sessionId},
      );
}

final steerClientProvider = Provider<SteerClient>((ref) => SteerClient(ref.read(auraApiClientProvider)));

/// What the running turns of one conversation said about the messages sent to them.
@immutable
class SteerReceipts {
  const SteerReceipts({this.taken = const {}, this.refused = const {}, this.unnamed = 0});

  final Set<String> taken;
  final Set<String> refused;

  /// How often a server older than message ids said it took something, without saying what.
  final int unnamed;
}

class SteerReceiptsNotifier extends Notifier<SteerReceipts> {
  SteerReceiptsNotifier(this.conversationId);

  final String conversationId;

  @override
  SteerReceipts build() => const SteerReceipts();

  /// Reads one frame of the turn. Any other frame type changes nothing.
  void read(String? type, Map<String, dynamic>? data) {
    if (type != 'redirected' && type != 'redirect_failed') return;
    final raw = data?['ids'];
    if (raw is! List) {
      if (type == 'redirected') {
        state = SteerReceipts(taken: state.taken, refused: state.refused, unnamed: state.unnamed + 1);
      }
      return;
    }
    final ids = {for (final id in raw) if (id != null && '$id'.isNotEmpty) '$id'};
    if (ids.isEmpty) return;
    state = type == 'redirected'
        ? SteerReceipts(taken: {...state.taken, ...ids}, refused: state.refused, unnamed: state.unnamed)
        : SteerReceipts(taken: state.taken, refused: {...state.refused, ...ids}, unnamed: state.unnamed);
  }
}

final steerReceiptsProvider = NotifierProvider.family<SteerReceiptsNotifier, SteerReceipts, String>(
  (conversationId) => SteerReceiptsNotifier(conversationId),
);

/// The person's words a `redirected` frame says the run took in, in order.
List<String> steeredTexts(Map<String, dynamic>? data) {
  final raw = data?['instructions'];
  if (raw is! List) return const [];
  return [for (final t in raw) if ('${t ?? ''}'.trim().isNotEmpty) '$t'.trim()];
}
