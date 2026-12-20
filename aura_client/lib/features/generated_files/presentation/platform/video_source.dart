/// A [VideoPlayerController] for a downloaded video's bytes: a temporary file on Android and iOS,
/// a `blob:` URL on the web (the player cannot send the sign-in headers a file URL would need).
library;

export 'video_source_io.dart' if (dart.library.js_interop) 'video_source_web.dart';
