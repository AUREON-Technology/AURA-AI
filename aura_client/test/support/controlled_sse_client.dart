// A chat stream the test drives: every request gets its own reply stream, which stays open
// until the test ends it. Used to hold several replies in flight at once.
import 'dart:async';

import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:flutter_test/flutter_test.dart';

typedef ControlledRequest = ({
  String sessionId,
  String message,
  String agentId,
  List<String> approvalIds,
  List<ChatImageAttachment> images,
  String? workspaceRoot,
  bool isolation,
});

/// One reply stream, written by the test.
class ControlledReply {
  final controller = StreamController<SseChatEvent>();

  void frame(String type, Map<String, dynamic> data) => controller.add(SseChatEvent.fromWire(type, data));

  void token(String text) => frame('token', {'text': text});

  /// Ends the reply with a `done` frame.
  void done([Map<String, dynamic> meta = const {}]) {
    frame('done', meta);
    unawaited(controller.close());
  }
}

class ControlledSseClient extends SseAgentClient {
  ControlledSseClient(super.ref);

  final requests = <ControlledRequest>[];
  final _replies = <String, List<ControlledReply>>{};

  /// The newest reply stream opened for [sessionId].
  ControlledReply reply(String sessionId) => _replies[sessionId]!.last;

  /// Waits until [sessionId] has had [count] requests (for `test`, not `testWidgets`).
  Future<void> opened(String sessionId, {int count = 1}) async {
    final deadline = DateTime.now().add(const Duration(seconds: 5));
    while ((_replies[sessionId]?.length ?? 0) < count) {
      if (DateTime.now().isAfter(deadline)) fail('no request number $count for $sessionId');
      await Future<void>.delayed(const Duration(milliseconds: 1));
    }
  }

  /// Ends every reply still open, so no turn is left waiting when a test finishes.
  Future<void> closeAll() async {
    for (final reply in _replies.values.expand((r) => r)) {
      if (!reply.controller.isClosed) unawaited(reply.controller.close());
    }
    await Future<void>.delayed(const Duration(milliseconds: 20));
  }

  @override
  Stream<SseChatEvent> streamAgentEvents({
    required String message,
    required String sessionId,
    required String agentId,
    bool useKnowledge = true,
    bool useMemory = true,
    bool useTools = true,
    List<String> approvalIds = const [],
    String? correlationId,
    int maxOutputTokens = 1024,
    double temperature = 0.3,
    List<ChatImageAttachment> images = const [],
    String? workspaceRoot,
    bool desktopTaskIsolation = false,
  }) {
    requests.add((
      sessionId: sessionId,
      message: message,
      agentId: agentId,
      approvalIds: List.of(approvalIds),
      images: List.of(images),
      workspaceRoot: workspaceRoot,
      isolation: desktopTaskIsolation,
    ));
    final reply = ControlledReply();
    _replies.putIfAbsent(sessionId, () => []).add(reply);
    return reply.controller.stream;
  }
}
