import 'package:flutter/rendering.dart';
import 'package:flutter/widgets.dart';

/// A line of text with formulas in it.
///
/// Flutter gives the inline widgets of a right-to-left line their places from left to right: with
/// "حيث C ثابت و x موجب" the C is drawn where the x belongs, in a gap of the x's width (seen on
/// Flutter 3.44.6). So such a line is laid out a second time, handing the sizes over in the order
/// they are placed in. When a Flutter version places them right by itself, the boxes of a line no
/// longer come left to right and nothing is changed.
class MathRichText extends RichText {
  MathRichText({
    super.key,
    required super.text,
    super.textAlign,
    super.textDirection,
    super.textScaler,
    super.selectionRegistrar,
    super.selectionColor,
  });

  @override
  RenderParagraph createRenderObject(BuildContext context) => RenderMathParagraph(
        text,
        textAlign: textAlign,
        textDirection: textDirection ?? Directionality.of(context),
        textScaler: textScaler,
        locale: locale ?? Localizations.maybeLocaleOf(context),
        registrar: selectionRegistrar,
        selectionColor: selectionColor,
      );
}

class RenderMathParagraph extends RenderParagraph {
  RenderMathParagraph(
    super.text, {
    super.textAlign,
    required super.textDirection,
    super.textScaler,
    super.locale,
    super.registrar,
    super.selectionColor,
  });

  /// `_order[i]` is the child whose size and place the i-th box is; null for "as they come".
  List<int>? _order;
  List<TextBox> _boxes = const [];

  @override
  List<PlaceholderDimensions> layoutInlineChildren(
    double maxWidth,
    ChildLayouter layoutChild,
    ChildBaselineGetter getChildBaseline,
  ) {
    final sizes = super.layoutInlineChildren(maxWidth, layoutChild, getChildBaseline);
    final order = _order;
    return order == null || order.length != sizes.length ? sizes : [for (final i in order) sizes[i]];
  }

  @override
  void positionInlineChildren(List<TextBox> boxes) {
    _boxes = boxes;
    final order = _order;
    if (order == null || order.length != boxes.length) return super.positionInlineChildren(boxes);
    final places = List<TextBox>.of(boxes);
    for (var i = 0; i < boxes.length; i++) {
      places[order[i]] = boxes[i];
    }
    super.positionInlineChildren(places);
  }

  @override
  void performLayout() {
    _order = null;
    super.performLayout();
    if (textDirection != TextDirection.rtl || _boxes.length < 2) return;
    final order = _swappedLines(_boxes);
    if (order == null) return;
    _order = order;
    super.performLayout();
  }

  /// The children's order with each left-to-right run of boxes on one line turned round, or null
  /// when there is no such run.
  static List<int>? _swappedLines(List<TextBox> boxes) {
    final order = <int>[];
    var swapped = false;
    var from = 0;
    for (var i = 1; i <= boxes.length; i++) {
      final sameRun = i < boxes.length &&
          boxes[i].left > boxes[i - 1].left &&
          boxes[i].top < boxes[i - 1].bottom &&
          boxes[i].bottom > boxes[i - 1].top;
      if (sameRun) continue;
      for (var k = i - 1; k >= from; k--) {
        order.add(k);
      }
      swapped = swapped || i - from > 1;
      from = i;
    }
    return swapped ? order : null;
  }
}
