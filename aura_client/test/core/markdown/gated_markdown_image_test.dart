import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/markdown/gated_markdown_image.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_markdown/flutter_markdown.dart';
import 'package:flutter_test/flutter_test.dart';

// 1x1 transparent PNG.
final _png = Uint8List.fromList(const [
  0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x0d, 0x49, 0x48, 0x44, 0x52, //
  0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01, 0x08, 0x06, 0x00, 0x00, 0x00, 0x1f, 0x15, 0xc4,
  0x89, 0x00, 0x00, 0x00, 0x0d, 0x49, 0x44, 0x41, 0x54, 0x78, 0x9c, 0x63, 0xf8, 0xff, 0xff, 0x3f,
  0x00, 0x05, 0xfe, 0x02, 0xfe, 0xa7, 0x35, 0x81, 0x84, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4e,
  0x44, 0xae, 0x42, 0x60, 0x82,
]);

/// Records every URL a provider was built for and serves a fixed PNG, so nothing touches the network.
class _RecordingProvider extends ImageProvider<_RecordingProvider> {
  _RecordingProvider(this.uri, this.log);
  final Uri uri;
  final List<Uri> log;

  @override
  Future<_RecordingProvider> obtainKey(ImageConfiguration configuration) async => this;

  @override
  ImageStreamCompleter loadImage(_RecordingProvider key, ImageDecoderCallback decode) {
    log.add(uri);
    return OneFrameImageStreamCompleter(
      ui.ImmutableBuffer.fromUint8List(_png).then((buffer) => decode(buffer)).then(
            (codec) async => ImageInfo(image: (await codec.getNextFrame()).image),
          ),
    );
  }
}

Widget _app(String markdown) => MaterialApp(
      theme: AuraThemeV2.dark,
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
      ],
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: MarkdownBody(data: markdown, sizedImageBuilder: gatedMarkdownImage)),
    );

void main() {
  final requested = <Uri>[];
  final original = remoteMarkdownImageProviderFactory;

  setUp(() {
    requested.clear();
    remoteMarkdownImageProviderFactory = (uri) => _RecordingProvider(uri, requested);
  });
  tearDown(() => remoteMarkdownImageProviderFactory = original);

  final en = AppLocalizationsEn();

  testWidgets('a remote image is not requested until it is tapped, then it loads', (tester) async {
    await tester.pumpWidget(_app('hello ![x](https://attacker.example/p?d=secret) bye'));
    await tester.pumpAndSettle();

    expect(find.text(en.markdownImageTapToLoad('attacker.example')), findsOneWidget);
    expect(find.byType(Image), findsNothing);
    expect(requested, isEmpty, reason: 'no request may be made before the tap');

    await tester.tap(find.byKey(const ValueKey('remote-markdown-image-load')));
    await tester.pumpAndSettle();

    expect(requested, [Uri.parse('https://attacker.example/p?d=secret')]);
    expect(find.byType(Image), findsOneWidget);
    expect(find.byKey(const ValueKey('remote-markdown-image-load')), findsNothing);
  });

  testWidgets('http images are gated too', (tester) async {
    await tester.pumpWidget(_app('![](http://insecure.example/a.png)'));
    await tester.pumpAndSettle();
    expect(find.text(en.markdownImageTapToLoad('insecure.example')), findsOneWidget);
    expect(requested, isEmpty);
  });

  testWidgets('data: images render locally with no remote request', (tester) async {
    final b64 = Uri.dataFromBytes(_png, mimeType: 'image/png').toString();
    await tester.pumpWidget(_app('![dot]($b64)'));
    await tester.pumpAndSettle();
    expect(find.byType(Image), findsOneWidget);
    expect(find.byKey(const ValueKey('remote-markdown-image-load')), findsNothing);
    expect(requested, isEmpty);
  });

  testWidgets('file: and relative paths are never opened; alt text shows instead', (tester) async {
    await tester.pumpWidget(_app('![local alt](file:///etc/passwd)\n\n![rel alt](images/a.png)'));
    await tester.pumpAndSettle();
    expect(find.byType(Image), findsNothing);
    expect(find.text('local alt'), findsOneWidget);
    expect(find.text('rel alt'), findsOneWidget);
    expect(requested, isEmpty);
  });
}
