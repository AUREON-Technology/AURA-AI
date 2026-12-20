import 'dart:typed_data';

import 'save_download.dart';

/// The browser downloads it; the person opens it from there.
Future<bool> openDownloadedFile({required String fileName, required Uint8List bytes}) =>
    saveDownload(fileName: fileName, bytes: bytes);
