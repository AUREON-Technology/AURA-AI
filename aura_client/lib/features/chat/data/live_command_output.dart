// A running command's output as it arrives (ADR-085's `tool_output` frames), held in memory only
// while its step runs. It is never written to the database or synced: the step's own result,
// stored as today, is what a reply keeps once the command has finished.
import 'package:flutter/foundation.dart';

import 'turn_meta.dart';

/// The most live text one step keeps, in characters (~200 KB). Past it the oldest text goes.
const kLiveOutputMaxChars = 200 * 1024;

/// One piece of output and the stream it came from.
class LiveOutputChunk {
  const LiveOutputChunk(this.text, {this.stderr = false});
  final String text;
  final bool stderr;
}

/// The live output of one running step: chunks in order, at most [maxChars] of them in all.
class LiveOutputBuffer extends ChangeNotifier {
  LiveOutputBuffer({this.maxChars = kLiveOutputMaxChars});

  final int maxChars;
  final List<LiveOutputChunk> _chunks = [];
  int _length = 0;
  bool _truncated = false;

  List<LiveOutputChunk> get chunks => List.unmodifiable(_chunks);

  /// Characters held now (never more than [maxChars]).
  int get length => _length;

  /// Whether older output was dropped to stay under [maxChars].
  bool get truncated => _truncated;

  bool get isEmpty => _length == 0;

  /// All the text held, in order.
  String get text => _chunks.map((c) => c.text).join();

  void append(String data, {bool stderr = false}) {
    if (data.isEmpty) return;
    var piece = data;
    if (piece.length > maxChars) {
      piece = piece.substring(piece.length - maxChars);
      _truncated = true;
    }
    final last = _chunks.isEmpty ? null : _chunks.last;
    if (last != null && last.stderr == stderr) {
      _chunks[_chunks.length - 1] = LiveOutputChunk(last.text + piece, stderr: stderr);
    } else {
      _chunks.add(LiveOutputChunk(piece, stderr: stderr));
    }
    _length += piece.length;
    // Drop from the front until the whole fits again.
    while (_length > maxChars && _chunks.isNotEmpty) {
      final over = _length - maxChars;
      final first = _chunks.first;
      if (first.text.length <= over) {
        _chunks.removeAt(0);
        _length -= first.text.length;
      } else {
        _chunks[0] = LiveOutputChunk(first.text.substring(over), stderr: first.stderr);
        _length -= over;
      }
      _truncated = true;
    }
    notifyListeners();
  }

  void clear() {
    if (_chunks.isEmpty && !_truncated) return;
    _chunks.clear();
    _length = 0;
    _truncated = false;
    notifyListeners();
  }
}

/// Every running step's live output, by the reply it belongs to ([scope], the assistant message's
/// id) and the step's id. App-wide and in memory, so the phone, web and desktop step lists read the
/// same buffers the chat stream writes.
class LiveCommandOutputs {
  LiveCommandOutputs._();

  static final LiveCommandOutputs instance = LiveCommandOutputs._();

  final Map<String, LiveOutputBuffer> _buffers = {};

  static String _key(String scope, String? stepId) => '$scope\u0000${stepId ?? ''}';

  /// The buffer for [stepId] in [scope], made empty when there is none yet.
  LiveOutputBuffer buffer(String scope, String? stepId) =>
      _buffers.putIfAbsent(_key(scope, stepId), LiveOutputBuffer.new);

  /// The buffer if one exists; never makes one.
  LiveOutputBuffer? peek(String scope, String? stepId) => _buffers[_key(scope, stepId)];

  void append(String scope, String? stepId, String data, {bool stderr = false}) =>
      buffer(scope, stepId).append(data, stderr: stderr);

  /// Forgets one step's output (its step finished; its result shows instead).
  void clearStep(String scope, String? stepId) => _buffers.remove(_key(scope, stepId))?.clear();

  /// Forgets every step of a reply (the turn ended).
  void clearScope(String scope) {
    final prefix = '$scope\u0000';
    final keys = _buffers.keys.where((k) => k.startsWith(prefix)).toList();
    for (final k in keys) {
      _buffers.remove(k)?.clear();
    }
  }
}

/// Which step a `tool_output` frame from [tool] belongs to: the newest running step of that tool,
/// else the newest running step, else null (no step to show it under). The frame names no step;
/// the server sends it between the running and finished frames of the step that prints it.
TurnStep? liveOutputStep(List<TurnStep> steps, String? tool) {
  TurnStep? anyRunning;
  for (var i = steps.length - 1; i >= 0; i--) {
    final s = steps[i];
    if (s.status != 'running') continue;
    if (tool != null && s.tool == tool) return s;
    anyRunning ??= s;
  }
  return anyRunning;
}
