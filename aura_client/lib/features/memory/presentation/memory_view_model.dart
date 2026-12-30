import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../chat/data/memory_repository.dart';

class MemoryUiState {
  final bool loading;

  /// The failure itself, not its `toString()`, so the page can render it
  /// through `AuraFailure` (audit F-33).
  final Object? error;
  final List<MemoryItem> items;

  const MemoryUiState({this.loading = false, this.error, this.items = const []});

  MemoryUiState copyWith({bool? loading, Object? error, bool clearError = false, List<MemoryItem>? items}) =>
      MemoryUiState(
        loading: loading ?? this.loading,
        error: clearError ? null : (error ?? this.error),
        items: items ?? this.items,
      );
}

/// What AURA remembers, for Settings > Personalization.
class MemoryViewModel extends Notifier<MemoryUiState> {
  @override
  MemoryUiState build() {
    Future.microtask(refresh);
    return const MemoryUiState(loading: true);
  }

  Future<void> refresh() async {
    state = state.copyWith(loading: true, clearError: true);
    final repository = ref.read(memoryRepositoryProvider);
    try {
      final items = await repository.syncMemories(throwOnFailure: true);
      state = state.copyWith(loading: false, items: items);
    } catch (e) {
      // Still show what this device has, but say the list may be stale.
      List<MemoryItem>? cached;
      try {
        cached = await repository.loadLocalMemories();
      } catch (_) {}
      state = state.copyWith(loading: false, items: cached, error: e);
    }
  }

  /// Remembers [text], in place of [replacing] when given. The server has no edit: the old words
  /// are forgotten first, because a new sentence close to one it still holds is folded into that
  /// one, and forgetting the old one afterwards would then lose both.
  Future<MemorySaveOutcome> write(String text, {MemoryItem? replacing}) async {
    final repository = ref.read(memoryRepositoryProvider);
    if (replacing != null) await repository.deleteMemory(replacing.id);
    Future<MemorySaveOutcome> save(String words) =>
        repository.saveMemory(words, kind: replacing?.kind ?? 'semantic', subject: replacing?.subject);
    try {
      return await save(text);
    } catch (_) {
      // The new words were refused: what was there before the edit goes back.
      if (replacing != null) await save(replacing.content);
      rethrow;
    } finally {
      await refresh();
    }
  }

  /// Forgets a memory. Returns whether the server confirmed it; throws when
  /// the delete could not even be recorded on this device. Either way the
  /// page tells the user -- a failed delete used to vanish silently.
  Future<bool> remove(String id) async {
    final confirmed = await ref.read(memoryRepositoryProvider).deleteMemory(id);
    await refresh();
    return confirmed;
  }

  /// Forgets every memory, a page of the server's list at a time. Returns whether the server
  /// confirmed them all; one it did not is gone here and sent again until it does.
  Future<bool> clear() async {
    final repository = ref.read(memoryRepositoryProvider);
    var confirmed = true;
    while (state.items.isNotEmpty) {
      final ids = [for (final item in state.items) item.id];
      for (var i = 0; i < ids.length; i += 5) {
        final done = await Future.wait(ids.skip(i).take(5).map(repository.deleteMemory));
        confirmed = confirmed && !done.contains(false);
      }
      await refresh();
      // The same rows again: they cannot be deleted from here, so stop rather than go round.
      if (state.items.any((item) => ids.contains(item.id))) return false;
      if (state.error != null) return false;
    }
    return confirmed;
  }
}

final memoryViewModelProvider =
    NotifierProvider<MemoryViewModel, MemoryUiState>(MemoryViewModel.new);
