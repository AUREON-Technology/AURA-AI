import 'dart:io';
import 'dart:typed_data';

import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:url_launcher/url_launcher.dart';

/// Writes the bytes to this app's temporary folder, under [fileName] (folder and unsafe characters
/// removed), and asks the system to open that file.
Future<bool> openDownloadedFile({required String fileName, required Uint8List bytes}) async {
  final dir = Directory(p.join((await getTemporaryDirectory()).path, 'aura_files'));
  await dir.create(recursive: true);
  final safe = p.basename(fileName).replaceAll(RegExp(r'[\\/:*?"<>|\x00-\x1F]'), '_');
  final file = File(p.join(dir.path, safe.isEmpty ? 'file' : safe));
  await file.writeAsBytes(bytes, flush: true);
  try {
    return await launchUrl(Uri.file(file.path), mode: LaunchMode.externalApplication);
  } catch (_) {
    return false;
  }
}
