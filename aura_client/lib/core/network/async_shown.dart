/// How a page shows an [AsyncValue], and which failures the app repeats by itself.
///
/// Riverpod repeats a failed provider up to ten times (about 38 seconds), and between two tries its
/// state is *loading*, carrying the error. `AsyncValue.when` draws that as a spinner, so a page that
/// had already failed looked like one still opening (desktop test, 2026-12-30).
library;

import 'package:flutter/widgets.dart' show Widget;
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'aura_api_error.dart';

extension AsyncShown<T> on AsyncValue<T> {
  /// Like [AsyncValue.when], but while a failed load is being repeated it shows what is known: the
  /// value that was there, else the error at once, with `retrying` true so the page can say that it
  /// is trying again.
  Widget whenShown({
    bool skipLoadingOnReload = false,
    required Widget Function() loading,
    required Widget Function(Object error, bool retrying) error,
    required Widget Function(T data) data,
  }) {
    if (isLoading && hasError && retrying) {
      return hasValue ? data(requireValue) : error(this.error!, true);
    }
    return when(
      skipLoadingOnReload: skipLoadingOnReload,
      loading: loading,
      error: (e, _) => error(e, false),
      data: data,
    );
  }
}

const _passing = {401, 408, 429};

/// The app's rule for repeating a failed provider. A refusal (a 4xx) is the server's answer: asking
/// ten more times gets the same one, late. Everything else keeps Riverpod's own rule, because a
/// server that is waking up, a timeout (408) and "too many requests" (429) do pass, and so does a
/// 401: a provider read while the sign-in is still being exchanged gets its answer a moment later.
Duration? retryProviderAfter(int retryCount, Object error) {
  if (error is AuraApiError) {
    final status = error.statusCode;
    if (status != null && status >= 400 && status < 500 && !_passing.contains(status)) return null;
  }
  return ProviderContainer.defaultRetry(retryCount, error);
}
