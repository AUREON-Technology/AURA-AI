// Terminal output with its colours: the basic ANSI SGR codes (30-37 and 90-97 colours, bold,
// reset) become text styles, and every other escape sequence is dropped rather than shown as
// `\x1b[...`. A lone carriage return rewrites its line, the way a progress bar does in a terminal.
import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';

import '../../data/live_command_output.dart';

/// The eight ANSI colours and their bright forms, in a shade that reads on [background].
class AnsiColors {
  const AnsiColors({required this.normal, required this.bright});

  final List<Color> normal;
  final List<Color> bright;

  /// For a dark terminal background.
  static const dark = AnsiColors(
    normal: [
      Color(0xFF6E7681), // black, lifted so it shows on a dark background
      Color(0xFFFF7B72),
      Color(0xFF3FB950),
      Color(0xFFD29922),
      Color(0xFF58A6FF),
      Color(0xFFBC8CFF),
      Color(0xFF39C5CF),
      Color(0xFFB1BAC4),
    ],
    bright: [
      Color(0xFF8B949E),
      Color(0xFFFFA198),
      Color(0xFF56D364),
      Color(0xFFE3B341),
      Color(0xFF79C0FF),
      Color(0xFFD2A8FF),
      Color(0xFF56D4DD),
      Color(0xFFF0F6FC),
    ],
  );

  /// For a light terminal background.
  static const light = AnsiColors(
    normal: [
      Color(0xFF24292F),
      Color(0xFFCF222E),
      Color(0xFF116329),
      Color(0xFF7D4E00),
      Color(0xFF0550AE),
      Color(0xFF8250DF),
      Color(0xFF1B7C83),
      Color(0xFF6E7781),
    ],
    bright: [
      Color(0xFF57606A),
      Color(0xFFA40E26),
      Color(0xFF1A7F37),
      Color(0xFF633C01),
      Color(0xFF218BFF),
      Color(0xFFA475F9),
      Color(0xFF3192AA),
      Color(0xFF8C959F),
    ],
  );

  static AnsiColors of(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark ? dark : light;
}

/// A piece of output to draw, with the colour its text takes where no code sets one.
class AnsiSegment {
  const AnsiSegment(this.text, {this.defaultColor});
  final String text;
  final Color? defaultColor;
}

final _special = RegExp('[\x1b\r\n\x08\x07]');
final _csi = RegExp(r'\x1b\[([0-9;?]*)([ -/]*)([@-~])');
final _osc = RegExp('\x1b\\][^\x07\x1b]*(\x07|\x1b\\\\)?');

/// [segments] as styled spans on [base]. Only the last [maxLines] lines are kept, with the colour
/// state of the lines before them carried in.
List<TextSpan> ansiSpans(
  List<AnsiSegment> segments, {
  required TextStyle base,
  required AnsiColors colors,
  int? maxLines,
}) {
  final spans = <TextSpan>[];
  final lineStarts = <int>[0];
  Color? fg;
  var bold = false;
  var pendingCr = false;
  final buf = StringBuffer();
  Color? segmentDefault;

  void flush() {
    if (buf.isEmpty) return;
    spans.add(TextSpan(
      text: buf.toString(),
      style: base.copyWith(
        color: fg ?? segmentDefault ?? base.color,
        fontWeight: bold ? FontWeight.w700 : null,
      ),
    ));
    buf.clear();
  }

  void rewriteLine() {
    flush();
    spans.removeRange(lineStarts.last, spans.length);
  }

  void applySgr(String params) {
    final codes = params.isEmpty ? const [0] : params.split(';').map((p) => int.tryParse(p) ?? 0).toList();
    for (var i = 0; i < codes.length; i++) {
      final c = codes[i];
      if (c == 0) {
        fg = null;
        bold = false;
      } else if (c == 1) {
        bold = true;
      } else if (c == 22) {
        bold = false;
      } else if (c >= 30 && c <= 37) {
        fg = colors.normal[c - 30];
      } else if (c >= 90 && c <= 97) {
        fg = colors.bright[c - 90];
      } else if (c == 39) {
        fg = null;
      } else if (c == 38 || c == 48) {
        // 256-colour and true-colour forms: not drawn; skip their arguments so they are not
        // read as codes of their own.
        if (i + 1 < codes.length && codes[i + 1] == 5) {
          i += 2;
        } else if (i + 1 < codes.length && codes[i + 1] == 2) {
          i += 4;
        }
      }
    }
  }

  for (final segment in segments) {
    final t = segment.text;
    if (segmentDefault != segment.defaultColor) {
      flush();
      segmentDefault = segment.defaultColor;
    }
    var i = 0;
    while (i < t.length) {
      if (pendingCr) {
        pendingCr = false;
        if (t.codeUnitAt(i) != 0x0A) rewriteLine();
      }
      final at = t.indexOf(_special, i);
      if (at < 0) {
        buf.write(t.substring(i));
        break;
      }
      if (at > i) buf.write(t.substring(i, at));
      i = at;
      final ch = t[i];
      if (ch == '\n') {
        buf.write('\n');
        flush();
        lineStarts.add(spans.length);
        i++;
      } else if (ch == '\r') {
        i++;
        if (i >= t.length) {
          pendingCr = true;
        } else if (t[i] != '\n') {
          rewriteLine();
        }
      } else if (ch == '\x08' || ch == '\x07') {
        i++;
      } else {
        // ESC
        final csi = _csi.matchAsPrefix(t, i);
        if (csi != null) {
          if (csi.group(3) == 'm' && csi.group(2)!.isEmpty) {
            flush();
            applySgr(csi.group(1)!);
          }
          i = csi.end;
          continue;
        }
        final osc = _osc.matchAsPrefix(t, i);
        if (osc != null) {
          i = osc.end;
          continue;
        }
        // A lone ESC or a two-character sequence.
        i += i + 1 < t.length ? 2 : 1;
      }
    }
  }
  flush();

  if (maxLines != null) {
    // A trailing newline does not open a line of its own to count.
    var starts = lineStarts;
    if (starts.length > 1 && starts.last == spans.length) starts = starts.sublist(0, starts.length - 1);
    if (starts.length > maxLines) {
      return spans.sublist(starts[starts.length - maxLines]);
    }
  }
  return spans;
}

/// A step's or a job's output while it runs: monospace, left to right in every language, in its
/// colours, following the end as text arrives (unless the person scrolled up to read).
class LiveTerminalOutput extends StatefulWidget {
  const LiveTerminalOutput({
    super.key,
    required this.buffer,
    this.maxHeight = 220,
    this.maxLines = 2000,
    this.expand = false,
  });

  final LiveOutputBuffer buffer;

  /// The pane's height at most; ignored when [expand] fills the space it is given.
  final double maxHeight;
  final int maxLines;
  final bool expand;

  @override
  State<LiveTerminalOutput> createState() => _LiveTerminalOutputState();
}

class _LiveTerminalOutputState extends State<LiveTerminalOutput> {
  final _scroll = ScrollController();
  bool _follow = true;
  bool _scheduled = false;

  @override
  void initState() {
    super.initState();
    widget.buffer.addListener(_changed);
    _scroll.addListener(_onScroll);
    _jumpToEnd();
  }

  @override
  void didUpdateWidget(covariant LiveTerminalOutput oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.buffer, widget.buffer)) {
      oldWidget.buffer.removeListener(_changed);
      widget.buffer.addListener(_changed);
      _follow = true;
      _jumpToEnd();
    }
  }

  @override
  void dispose() {
    widget.buffer.removeListener(_changed);
    _scroll.dispose();
    super.dispose();
  }

  void _onScroll() {
    if (!_scroll.hasClients) return;
    final pos = _scroll.position;
    _follow = pos.pixels >= pos.maxScrollExtent - 24;
  }

  void _changed() {
    if (!mounted) return;
    setState(() {});
    if (_follow) _jumpToEnd();
  }

  void _jumpToEnd() {
    if (_scheduled) return;
    _scheduled = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _scheduled = false;
      if (!mounted || !_scroll.hasClients) return;
      _scroll.jumpTo(_scroll.position.maxScrollExtent);
    });
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final buffer = widget.buffer;
    final base = AuraTypography.code(palette, color: palette.textSecondary, fontSize: 12);
    final spans = ansiSpans(
      [
        for (final c in buffer.chunks)
          AnsiSegment(c.text, defaultColor: c.stderr ? palette.danger : null),
      ],
      base: base,
      colors: AnsiColors.of(context),
      maxLines: widget.maxLines,
    );
    final scroller = SingleChildScrollView(
      controller: _scroll,
      padding: const EdgeInsets.all(AuraSpacing.sm),
      child: SizedBox(
        width: double.infinity,
        child: Text.rich(
          TextSpan(style: base, children: spans),
          key: const Key('live-terminal-text'),
          softWrap: true,
        ),
      ),
    );
    return LtrContent(
      child: Container(
        key: const Key('live-terminal-output'),
        width: double.infinity,
        constraints: widget.expand ? null : BoxConstraints(maxHeight: widget.maxHeight),
        decoration: BoxDecoration(
          color: palette.background,
          borderRadius: BorderRadius.circular(AuraRadius.sm),
          border: Border.all(color: palette.border),
        ),
        child: scroller,
      ),
    );
  }
}

/// The live output of one running step, under that step: nothing until the first text arrives.
class LiveStepOutput extends StatefulWidget {
  const LiveStepOutput({super.key, required this.scope, required this.stepId});

  /// The reply the step belongs to (its assistant message's id).
  final String scope;
  final String? stepId;

  @override
  State<LiveStepOutput> createState() => _LiveStepOutputState();
}

class _LiveStepOutputState extends State<LiveStepOutput> {
  late LiveOutputBuffer _buffer;

  @override
  void initState() {
    super.initState();
    _bind();
  }

  void _bind() {
    _buffer = LiveCommandOutputs.instance.buffer(widget.scope, widget.stepId);
    _buffer.addListener(_changed);
  }

  @override
  void didUpdateWidget(covariant LiveStepOutput oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.scope != widget.scope || oldWidget.stepId != widget.stepId) {
      _buffer.removeListener(_changed);
      _bind();
    }
  }

  @override
  void dispose() {
    _buffer.removeListener(_changed);
    super.dispose();
  }

  bool _shown = false;

  void _changed() {
    // Only the first text (or a clear) changes whether the pane is drawn; the pane follows the
    // rest itself.
    if (mounted && _shown == _buffer.isEmpty) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    _shown = !_buffer.isEmpty;
    if (!_shown) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: AuraSpacing.xs),
      child: LiveTerminalOutput(buffer: _buffer),
    );
  }
}
