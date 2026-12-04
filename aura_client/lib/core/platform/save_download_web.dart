import 'dart:js_interop';
import 'dart:typed_data';

@JS('Blob')
extension type _Blob._(JSObject _) implements JSObject {
  external factory _Blob(JSArray<JSAny> parts, _BlobOptions options);
}

extension type _BlobOptions._(JSObject _) implements JSObject {
  external factory _BlobOptions({String type});
}

@JS('URL.createObjectURL')
external String _createObjectUrl(_Blob blob);

@JS('URL.revokeObjectURL')
external void _revokeObjectUrl(String url);

@JS('document.createElement')
external _Anchor _createElement(String tag);

extension type _Anchor._(JSObject _) implements JSObject {
  external set href(String value);
  external set download(String value);
  external void click();
}

/// A `blob:` URL clicked through an `<a download>`: the browser saves it, with no request to any
/// host, so the `/app/` content security policy needs nothing new.
Future<bool> saveDownload({required String fileName, required Uint8List bytes, String? dialogTitle}) async {
  final url = _createObjectUrl(_Blob(<JSAny>[bytes.toJS].toJS, _BlobOptions(type: 'application/octet-stream')));
  try {
    final anchor = _createElement('a')
      ..href = url
      ..download = fileName;
    anchor.click();
  } finally {
    // After the click has been handled; revoking at once can cancel the download in some browsers.
    Future<void>.delayed(const Duration(seconds: 30), () => _revokeObjectUrl(url));
  }
  return true;
}
