/// Browser tab signals the app cannot get from Flutter's own lifecycle on the web.
///
/// [tabResumeSignals] fires when the tab becomes visible again or the browser comes back online,
/// so a refocused tab can sync at once instead of waiting for the next timer tick (W-24).
/// [onPageHide] runs a best-effort callback when the page is being hidden or unloaded (`pagehide`,
/// and `visibilitychange` to hidden), the last point a synchronous write can still be made
/// (W-10). Both are no-ops (an empty stream, a callback that never runs) off the web.
library;

export 'page_lifecycle_stub.dart'
    if (dart.library.js_interop) 'page_lifecycle_web.dart';
