import 'dart:convert';
import 'dart:typed_data';

import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_image_attachments.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

/// A real 1x1 PNG, so `Image.memory` can decode it in widget tests.
final _png = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
);

ChatImageAttachment _image(String name, [Uint8List? bytes]) =>
    ChatImageAttachment(bytes: bytes ?? _png, name: name);

const _on = VisionCapabilities(
  enabled: true, available: true, maxImages: 2, maxImageBytes: 1024 * 1024);

Widget _wrap(Widget child, {required VisionCapabilities capabilities}) {
  return ProviderScope(
    overrides: [
      visionCapabilitiesProvider.overrideWith((ref) async => capabilities),
    ],
    child: MaterialApp(
      theme: AuraThemeV2.light,
      home: Scaffold(
        body: Column(children: [child, const PendingImagesStrip(conversationId: 'c1', enabled: true)]),
      ),
    ),
  );
}

void main() {
  group('request body', () {
    test('a text turn has no images key at all', () {
      final body = chatStreamBody(message: 'hi', sessionId: 's', agentId: 'orchestrator');
      expect(body.containsKey('images'), isFalse);
    });

    test('a turn with no workspace root has no workspace_root key at all', () {
      final body = chatStreamBody(message: 'hi', sessionId: 's', agentId: 'engineer');
      expect(body.containsKey('workspace_root'), isFalse);
    });

    test("the desktop IDE's active root goes as workspace_root (FSA-006)", () {
      final body = chatStreamBody(
        message: 'run the tests',
        sessionId: 's',
        agentId: 'engineer',
        workspaceRoot: '/home/me/projects/aura',
      );
      expect(body['workspace_root'], '/home/me/projects/aura');
    });

    test('images go as base64 with the name-implied type, and their name (ADR-082)', () {
      final body = chatStreamBody(
        message: 'what is this?',
        sessionId: 's',
        agentId: 'orchestrator',
        images: [_image('shot.PNG'), _image('photo.jpeg')],
      );
      expect(body['images'], [
        {'media_type': 'image/png', 'data_base64': base64Encode(_png), 'name': 'shot.PNG'},
        {'media_type': 'image/jpeg', 'data_base64': base64Encode(_png), 'name': 'photo.jpeg'},
      ]);
      expect(jsonEncode(body), isA<String>());
    });

    test('an unknown extension sends no type claim and lets the server sniff', () {
      expect(_image('scan.heic').mediaType, '');
    });
  });

  group('capabilities', () {
    test('parse the gateway response', () {
      final caps = VisionCapabilities.fromJson({
        'vision': {'enabled': true, 'available': true, 'max_images': 4, 'max_image_bytes': 10},
      });
      expect(caps.canAttach, isTrue);
      expect(caps.maxImages, 4);
    });

    test('enabled without an available model offers nothing', () {
      final caps = VisionCapabilities.fromJson({
        'vision': {'enabled': true, 'available': false, 'max_images': 4},
      });
      expect(caps.canAttach, isFalse);
    });

    test('GET /api/v3/capabilities with the JWT; a gateway without the route means no images', () async {
      http.Request? recorded;
      final ok = MockClient((request) async {
        recorded = request;
        return http.Response(
          jsonEncode({'vision': {'enabled': true, 'available': true, 'max_images': 4, 'max_image_bytes': 99}}),
          200,
        );
      });
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
        capabilitiesClientProvider.overrideWith((ref) => CapabilitiesClient(ref, httpClient: ok)),
      ]);
      addTearDown(container.dispose);

      final caps = await container.read(capabilitiesClientProvider).vision();

      expect(caps.canAttach, isTrue);
      expect(recorded!.url.path, '/api/v3/capabilities');
      expect(recorded!.headers['Authorization'], 'Bearer jwt-test');

      final old = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
        capabilitiesClientProvider.overrideWith((ref) => CapabilitiesClient(
              ref,
              httpClient: MockClient((_) async => http.Response('{"detail":"Not Found"}', 404)),
            )),
      ]);
      addTearDown(old.dispose);
      expect((await old.read(capabilitiesClientProvider).vision()).canAttach, isFalse);
    });
  });

  // F25: a fetch that failed is not the server saying "no images". It used to be cached as
  // "unavailable" for the whole app session, so one dropped request hid the attach button
  // until the app was restarted.
  group('capabilities fetch failures (F25)', () {
    ProviderContainer scopeWith(http.Client client) {
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
        capabilitiesClientProvider.overrideWith((ref) => CapabilitiesClient(ref, httpClient: client)),
      ]);
      addTearDown(container.dispose);
      return container;
    }

    final okBody = jsonEncode({
      'vision': {'enabled': true, 'available': true, 'max_images': 4, 'max_image_bytes': 99},
    });

    test('a server error or a dropped connection is an error, not "unavailable"', () async {
      final down = scopeWith(MockClient((_) async => http.Response('{"detail":"busy"}', 503)));
      await expectLater(down.read(capabilitiesClientProvider).vision(), throwsA(anything));

      final offline = scopeWith(MockClient((_) async => throw http.ClientException('offline')));
      await expectLater(offline.read(capabilitiesClientProvider).vision(), throwsA(anything));
    });

    test('a failed check is not cached: the next look asks again', () async {
      var calls = 0;
      final c = scopeWith(MockClient((_) async {
        calls++;
        return calls == 1 ? http.Response('{"detail":"busy"}', 503) : http.Response(okBody, 200);
      }));

      final first = c.listen(visionCapabilitiesProvider, (_, _) {});
      await expectLater(c.read(visionCapabilitiesProvider.future), throwsA(anything));
      first.close();
      await Future<void>.delayed(Duration.zero);

      final again = c.listen(visionCapabilitiesProvider, (_, _) {});
      addTearDown(again.close);
      expect((await c.read(visionCapabilitiesProvider.future)).canAttach, isTrue);
      expect(calls, 2);
    });

    test('a successful answer is kept for the session', () async {
      var calls = 0;
      final c = scopeWith(MockClient((_) async {
        calls++;
        return http.Response(okBody, 200);
      }));

      final first = c.listen(visionCapabilitiesProvider, (_, _) {});
      await c.read(visionCapabilitiesProvider.future);
      first.close();
      await Future<void>.delayed(Duration.zero);
      final again = c.listen(visionCapabilitiesProvider, (_, _) {});
      addTearDown(again.close);
      await c.read(visionCapabilitiesProvider.future);
      expect(calls, 1);
    });

    testWidgets('after a failed check the button offers to check again, and then attaches',
        (tester) async {
      var calls = 0;
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
        capabilitiesClientProvider.overrideWith((ref) => CapabilitiesClient(
              ref,
              httpClient: MockClient((_) async {
                calls++;
                return calls == 1 ? http.Response('{"detail":"busy"}', 503) : http.Response(okBody, 200);
              }),
            )),
      ]);
      addTearDown(container.dispose);
      await tester.pumpWidget(UncontrolledProviderScope(
        container: container,
        child: const MaterialApp(home: Scaffold(body: AttachImageButton(conversationId: 'c1', enabled: true))),
      ));
      await tester.pumpAndSettle();

      final retry = find.byTooltip("Couldn't check whether images can be attached. Tap to try again.");
      expect(retry, findsOneWidget);
      await tester.tap(retry);
      await tester.pumpAndSettle();

      expect(calls, 2);
      expect(find.byTooltip('Attach image'), findsOneWidget);
    });
  });

  group('pending images', () {
    test('refuse past the count and the size limit', () {
      final container = ProviderContainer();
      addTearDown(container.dispose);
      final pending = container.read(pendingChatImagesProvider('c1').notifier);

      expect(pending.add(_image('a.png'), _on), isNull);
      expect(pending.add(_image('b.png', Uint8List(2 * 1024 * 1024)), _on), AttachRejection.tooLarge);
      expect(pending.add(_image('c.png'), _on), isNull);
      expect(pending.add(_image('d.png'), _on), AttachRejection.tooMany);
      expect(container.read(pendingChatImagesProvider('c1')).map((i) => i.name), ['a.png', 'c.png']);

      pending.removeAt(0);
      expect(container.read(pendingChatImagesProvider('c1')).single.name, 'c.png');
    });

    test('an image alone is enough to send', () {
      const state = ChatUiState();
      expect(state.canSend('  ', conversationId: 'a', isStreaming: false), isFalse);
      expect(state.canSend('  ', conversationId: 'a', isStreaming: false, hasImages: true), isTrue);
      expect(state.canSend('', conversationId: 'a', isStreaming: true, hasImages: true), isFalse);
    });

    test('the transcript note mirrors the server marker', () {
      expect(imagesAttachedNote(1), '[1 image attached]');
      expect(imagesAttachedNote(3), '[3 images attached]');
    });
  });

  group('AttachImageButton', () {
    testWidgets('is not offered when the gateway cannot understand images', (tester) async {
      await tester.pumpWidget(_wrap(
        const AttachImageButton(conversationId: 'c1', enabled: true),
        capabilities: VisionCapabilities.unavailable,
      ));
      await tester.pumpAndSettle();
      expect(find.byTooltip('Attach image'), findsNothing);
    });

    testWidgets('attaches picked images, shows labelled thumbnails, and removes them',
        (tester) async {
      await tester.pumpWidget(_wrap(
        AttachImageButton(
          conversationId: 'c1',
          enabled: true,
          pickFiles: () async => [
            PlatformFile(name: 'receipt.png', size: _png.length, bytes: _png),
          ],
        ),
        capabilities: _on,
      ));
      await tester.pumpAndSettle();

      await tester.tap(find.byTooltip('Attach image'));
      await tester.pumpAndSettle();

      expect(find.bySemanticsLabel('Attached image 1 of 1: receipt.png'), findsOneWidget);
      await tester.tap(find.byTooltip('Remove image 1'));
      await tester.pumpAndSettle();
      expect(find.bySemanticsLabel(RegExp('Attached image')), findsNothing);
    });

    testWidgets('explains a refused attachment instead of dropping it silently', (tester) async {
      await tester.pumpWidget(_wrap(
        AttachImageButton(
          conversationId: 'c1',
          enabled: true,
          pickFiles: () async => [
            for (final n in ['a.png', 'b.png', 'c.png'])
              PlatformFile(name: n, size: _png.length, bytes: _png),
          ],
        ),
        capabilities: _on,
      ));
      await tester.pumpAndSettle();

      await tester.tap(find.byTooltip('Attach image'));
      await tester.pumpAndSettle();

      expect(find.text('You can attach up to 2 images to one message.'), findsOneWidget);
      expect(find.byTooltip('Image limit reached'), findsOneWidget);
    });
  });
}
