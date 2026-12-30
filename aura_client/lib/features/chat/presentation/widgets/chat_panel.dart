import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';

const _panelBreakpoint = 768.0;

/// Opens what a button of the message box holds: a sheet on a phone, and on a wide screen a panel
/// beside what was tapped ([context]'s own box). [panelKey] names the panel for tests.
Future<T?> showChatPanel<T>(BuildContext context, {required WidgetBuilder builder, Key? panelKey}) {
  if (MediaQuery.sizeOf(context).width < _panelBreakpoint) {
    return showModalBottomSheet<T>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: builder,
    );
  }
  final box = context.findRenderObject();
  final anchor = box is RenderBox && box.hasSize ? box.localToGlobal(Offset.zero) & box.size : null;
  return showDialog<T>(
    context: context,
    barrierColor: Colors.transparent,
    builder: (dialog) => CustomSingleChildLayout(
      delegate: _BesideAnchor(anchor),
      child: Material(
        key: panelKey,
        color: Theme.of(dialog).colorScheme.surface,
        elevation: 12,
        clipBehavior: Clip.antiAlias,
        borderRadius: BorderRadius.circular(AuraRadius.lg),
        child: Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.lg),
          child: builder(dialog),
        ),
      ),
    ),
  );
}

/// Above the anchor when there is more room there, else below it, and always inside the window.
class _BesideAnchor extends SingleChildLayoutDelegate {
  const _BesideAnchor(this.anchor);

  final Rect? anchor;
  static const _width = 420.0;
  static const _gap = 8.0;

  bool _above(Size window) => anchor != null && anchor!.top >= window.height - anchor!.bottom;

  @override
  BoxConstraints getConstraintsForChild(BoxConstraints constraints) {
    final window = constraints.biggest;
    final a = anchor;
    final room = a == null ? window.height : (_above(window) ? a.top : window.height - a.bottom);
    return BoxConstraints(
      maxWidth: _width.clamp(0, window.width - 2 * _gap),
      // A button in the middle of a short window leaves little on either side: then it may overlap.
      maxHeight: (room - 2 * _gap).clamp((window.height * 0.6).clamp(0, 480), window.height - 2 * _gap),
    );
  }

  @override
  Offset getPositionForChild(Size window, Size child) {
    final a = anchor;
    if (a == null) return Offset((window.width - child.width) / 2, (window.height - child.height) / 2);
    final top = _above(window) ? a.top - _gap - child.height : a.bottom + _gap;
    // Under or over the button, growing towards the side with more room.
    final left = a.center.dx > window.width / 2 ? a.right - child.width : a.left;
    return Offset(
      left.clamp(_gap, window.width - child.width - _gap),
      top.clamp(_gap, window.height - child.height - _gap),
    );
  }

  @override
  bool shouldRelayout(_BesideAnchor old) => old.anchor != anchor;
}
