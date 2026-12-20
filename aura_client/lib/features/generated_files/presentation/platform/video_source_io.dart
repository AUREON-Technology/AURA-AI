import 'dart:io';
import 'dart:typed_data';

import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:video_player/video_player.dart';

Future<VideoPlayerController> videoControllerFor({required String id, required Uint8List bytes}) async {
  final dir = Directory(p.join((await getTemporaryDirectory()).path, 'aura_videos'));
  await dir.create(recursive: true);
  final safe = id.replaceAll(RegExp(r'[^A-Za-z0-9_-]'), '_');
  final file = File(p.join(dir.path, '$safe.mp4'));
  if (!await file.exists() || await file.length() != bytes.length) {
    await file.writeAsBytes(bytes, flush: true);
  }
  return VideoPlayerController.file(file);
}
