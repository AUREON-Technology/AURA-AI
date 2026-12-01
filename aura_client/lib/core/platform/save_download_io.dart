import 'dart:io';
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';

Future<bool> saveDownload({required String fileName, required Uint8List bytes, String? dialogTitle}) async {
  if (Platform.isAndroid || Platform.isIOS) {
    // The plugin writes the bytes to where the person chose.
    final path = await FilePicker.platform.saveFile(dialogTitle: dialogTitle, fileName: fileName, bytes: bytes);
    return path != null;
  }
  final path = await FilePicker.platform.saveFile(dialogTitle: dialogTitle, fileName: fileName);
  if (path == null) return false;
  await File(path).writeAsBytes(bytes, flush: true);
  return true;
}
