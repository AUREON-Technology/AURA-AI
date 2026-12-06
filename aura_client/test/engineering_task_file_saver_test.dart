// The real `taskFileSaverProvider` (not an override): it must go through `saveDownload`, the
// helper that works in a browser, and map its result to the provider's String? contract.
import 'dart:typed_data';

import 'package:aura_client/features/account/presentation/account_sections.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('saves through saveDownload and returns the name', () async {
    final calls = <(String, Uint8List)>[];
    final container = ProviderContainer(overrides: [
      saveDownloadProvider.overrideWithValue(({required fileName, required bytes, dialogTitle}) async {
        calls.add((fileName, bytes));
        return true;
      }),
    ]);
    addTearDown(container.dispose);
    final bytes = Uint8List.fromList([1, 2, 3]);
    expect(await container.read(taskFileSaverProvider)('p.zip', bytes), 'p.zip');
    expect(calls.single.$1, 'p.zip');
    expect(calls.single.$2, bytes);
  });

  test('returns null when the person cancelled', () async {
    final container = ProviderContainer(overrides: [
      saveDownloadProvider.overrideWithValue(({required fileName, required bytes, dialogTitle}) async => false),
    ]);
    addTearDown(container.dispose);
    expect(await container.read(taskFileSaverProvider)('p.zip', Uint8List(0)), isNull);
  });
}
