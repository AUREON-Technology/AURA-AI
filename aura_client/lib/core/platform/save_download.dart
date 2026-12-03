/// Saves [bytes] as a file the person keeps: a browser download on the web, a save dialog
/// elsewhere. Returns false when the person cancelled the dialog.
///
/// `file_picker`'s `saveFile` writes the bytes itself only on Android, iOS and macOS; on Linux and
/// Windows it returns the chosen path and writes nothing, and on the web it is not implemented.
library;

export 'save_download_io.dart' if (dart.library.js_interop) 'save_download_web.dart';
