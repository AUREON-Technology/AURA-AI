/// Opens bytes the app downloaded in the system's own app for them: a PDF reader, a spreadsheet
/// app, a video player. On the web the browser downloads the file instead (there is no system app
/// to hand it to). Returns false when nothing could open it, so the caller can offer to save it.
library;

export 'open_downloaded_file_io.dart' if (dart.library.js_interop) 'open_downloaded_file_web.dart';
