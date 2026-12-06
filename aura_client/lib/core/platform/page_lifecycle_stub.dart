/// Never emits: a native app has no tab to come back to (its own lifecycle covers it).
Stream<void> tabResumeSignals() => const Stream<void>.empty();

/// Nothing to hook off the web; the returned function removes nothing.
void Function() onPageHide(void Function() callback) => () {};
