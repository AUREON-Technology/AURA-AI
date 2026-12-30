/// The camera and the photo library of an iPhone or Android phone, for images that go with a
/// message. Elsewhere the file picker offers image files (`AttachImageButton.platformPick`).
library;

import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/services.dart' show PlatformException;
import 'package:image_picker/image_picker.dart';

/// The phone would not open its camera or photo library: permission refused, or none on it.
class PhotoAccessRefused implements Exception {
  const PhotoAccessRefused();
}

/// A phone's photo is often larger than the server takes, and may be HEIC, which it does not read.
/// Asking for this size and quality makes the phone hand over a smaller JPEG (a PNG stays one).
const _maxSide = 2048.0;
const _quality = 85;

/// Opens the camera. Empty when the person closes it without a photo.
Future<List<PlatformFile>> takePhoto({ImagePicker? picker}) => _read(() async {
      final photo = await (picker ?? ImagePicker()).pickImage(
        source: ImageSource.camera,
        maxWidth: _maxSide,
        maxHeight: _maxSide,
        imageQuality: _quality,
        requestFullMetadata: false,
      );
      return [?photo];
    });

/// Opens the photo library for up to [limit] photos.
Future<List<PlatformFile>> pickPhonePhotos(int limit, {ImagePicker? picker}) => _read(() async {
      final source = picker ?? ImagePicker();
      // The picker takes a limit of two or more; one is its own call.
      if (limit < 2) {
        final photo = await source.pickImage(
          source: ImageSource.gallery,
          maxWidth: _maxSide,
          maxHeight: _maxSide,
          imageQuality: _quality,
          requestFullMetadata: false,
        );
        return [?photo];
      }
      return source.pickMultiImage(
        maxWidth: _maxSide,
        maxHeight: _maxSide,
        imageQuality: _quality,
        limit: limit,
        requestFullMetadata: false,
      );
    });

Future<List<PlatformFile>> _read(Future<List<XFile>> Function() pick) async {
  final List<XFile> photos;
  try {
    photos = await pick();
  } on PlatformException {
    throw const PhotoAccessRefused();
  }
  return [
    for (final photo in photos)
      if (await photo.readAsBytes() case final bytes)
        PlatformFile(name: photoName(photo.name, bytes), size: bytes.length, bytes: bytes),
  ];
}

/// [name] with the ending its bytes call for. A phone that turns a HEIC photo into a JPEG may keep
/// the old name, and the name is what the message box and the server's hint go by.
String photoName(String name, Uint8List bytes) {
  final ending = switch (bytes) {
    [0xFF, 0xD8, 0xFF, ...] => 'jpg',
    [0x89, 0x50, 0x4E, 0x47, ...] => 'png',
    [0x52, 0x49, 0x46, 0x46, _, _, _, _, 0x57, 0x45, 0x42, 0x50, ...] => 'webp',
    _ => null,
  };
  if (ending == null) return name;
  final lower = name.toLowerCase();
  if (lower.endsWith('.$ending') || (ending == 'jpg' && lower.endsWith('.jpeg'))) return name;
  final dot = name.lastIndexOf('.');
  final stem = dot > 0 ? name.substring(0, dot) : name;
  return '${stem.isEmpty ? 'photo' : stem}.$ending';
}
