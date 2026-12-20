import 'dart:js_interop';
import 'dart:typed_data';

import 'package:video_player/video_player.dart';

@JS('Blob')
extension type _Blob._(JSObject _) implements JSObject {
  external factory _Blob(JSArray<JSAny> parts, _BlobOptions options);
}

extension type _BlobOptions._(JSObject _) implements JSObject {
  external factory _BlobOptions({String type});
}

@JS('URL.createObjectURL')
external String _createObjectUrl(_Blob blob);

/// A `blob:` URL of the bytes, so no request leaves the page and the `/app/` content security
/// policy needs only `media-src blob:`.
Future<VideoPlayerController> videoControllerFor({required String id, required Uint8List bytes}) async {
  final url = _createObjectUrl(_Blob(<JSAny>[bytes.toJS].toJS, _BlobOptions(type: 'video/mp4')));
  return VideoPlayerController.networkUrl(Uri.parse(url));
}
