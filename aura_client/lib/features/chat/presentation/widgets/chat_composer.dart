import 'package:aura_client/core/locale/text_direction.dart';
import 'package:flutter/foundation.dart' show kIsWeb, visibleForTesting;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_plan_choice.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/platform/web_capabilities.dart';
import 'package:aura_client/core/shortcuts/shortcut_reference.dart';
import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart' show kEngineerAgentId;
import 'package:aura_client/features/engineering/presentation/engineer_composer.dart';
import 'package:aura_client/features/permissions/presentation/permission_mode_chip.dart';

import '../../data/agents_repository.dart';
import '../../data/chat_repository.dart';
import '../chat_message_queue.dart';
import '../chat_view_model.dart';
import 'enter_to_send.dart';
import 'chat_skill_chip.dart';
import 'chat_add_menu.dart';
import 'chat_document_upload.dart';
import 'chat_files_widgets.dart';
import 'chat_image_attachments.dart';
import 'chat_model_chip.dart';
import 'chat_plan_sheet.dart';
import 'chat_repo_picker.dart';
import 'chat_settings_sheet.dart';
import 'chat_slash_menu.dart';
import 'voice_recorder_button.dart';
import 'package:aura_client/l10n/l10n.dart';

class ChatComposer extends ConsumerStatefulWidget {
  final TextEditingController controller;
  final bool isMobile;
  final VoidCallback onSend;

  /// The conversation this composer writes to, and the persona that answers there. Its lock,
  /// Stop button and attachments are that conversation's alone.
  final String conversationId;
  final String agentId;

  const ChatComposer({
    super.key,
    required this.controller,
    required this.isMobile,
    required this.onSend,
    required this.conversationId,
    required this.agentId,
    this.enabled = true,
    this.engineerStyle = false,
    this.footer,
    this.pill = false,
    this.alwaysShowSettings = false,
    @visibleForTesting this.isWeb = kIsWeb,
  });

  /// The Code screens' look (navy design): the field and its controls inside one pill with a
  /// round send button, drawn by [EngineerComposer]. Behaviour is the same either way.
  final bool engineerStyle;

  /// A small line under the box, in the Code look only.
  final String? footer;

  /// Draws the composer as Home's rounded box (an empty chat, navy redesign): the field and its
  /// buttons on one surface with a border, and a round Send. Only the look changes; every button,
  /// key and action is the same as in the ordinary composer.
  final bool pill;

  /// Shows the settings row (sources and tools, model, repository) above the box even after the
  /// chat has started. Off in the chat screen, where the header's settings button holds them once
  /// the first message is sent; on in panels that have no such header.
  final bool alwaysShowSettings;

  /// Whether this is the browser build, where Enter's meaning follows the input mode.
  final bool isWeb;

  /// False while the screen says sending cannot work right now (its computer is offline).
  final bool enabled;

  @override
  ConsumerState<ChatComposer> createState() => _ChatComposerState();
}

/// UX-11 adds three things to the field, all on this device and all through the ordinary send:
///
/// * Up in an empty field recalls this chat's earlier prompts, newest first; Down goes back.
/// * While a reply streams the field stays open, and Enter (or the queue button) holds what was
///   typed as one queued message. It is sent when that reply finishes on its own, through
///   [ChatComposer.onSend], so consent and every other check still apply. A reply that is
///   stopped, fails or waits on an approval leaves it unsent for the person to decide.
/// * A slash at the start opens a menu of what the composer already offers (plan, image,
///   document, shortcuts). Nothing typed after a slash is sent as a command.
class _ChatComposerState extends ConsumerState<ChatComposer> {
  final _documentButton = GlobalKey<AttachDocumentButtonState>();

  /// The reply whose end a queued message waits for.
  String? _replyId;

  /// Prompt history: loaded on the first Up, dropped after each send.
  List<String>? _history;
  int _historyIndex = -1;
  String _draft = '';
  String? _shown;

  int _slashSelected = 0;

  /// The text Escape closed the slash menu on; it stays closed until the text changes.
  String? _slashDismissedFor;

  @override
  void initState() {
    super.initState();
    widget.controller.addListener(_onTextChanged);
  }

  @override
  void didUpdateWidget(covariant ChatComposer oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.controller != widget.controller) {
      oldWidget.controller.removeListener(_onTextChanged);
      widget.controller.addListener(_onTextChanged);
    }
    if (oldWidget.conversationId != widget.conversationId) {
      _replyId = null;
      _forgetHistory();
    }
  }

  @override
  void dispose() {
    widget.controller.removeListener(_onTextChanged);
    super.dispose();
  }

  /// The + menu's "Create image": starts the message with "Create an image of " for the person to
  /// finish, keeping anything already typed after it. Sending it is still the person's own act.
  void _startImageRequest() {
    final prefix = context.l10n.chatCreateImagePrefix;
    final typed = widget.controller.text.trim();
    final text = typed.startsWith(prefix.trim()) ? widget.controller.text : '$prefix$typed';
    widget.controller.value = TextEditingValue(
      text: text,
      selection: TextSelection.collapsed(offset: text.length),
    );
  }

  void _forgetHistory() {
    _history = null;
    _historyIndex = -1;
    _shown = null;
  }

  void _onTextChanged() {
    // Typing over a recalled prompt makes it the draft: Up starts from the newest again.
    if (_historyIndex >= 0 && widget.controller.text != _shown) {
      _historyIndex = -1;
      _shown = null;
    }
    if (_slashDismissedFor != null && widget.controller.text != _slashDismissedFor) _slashDismissedFor = null;
  }

  void _setText(String text) {
    widget.controller.value = TextEditingValue(text: text, selection: TextSelection.collapsed(offset: text.length));
  }

  // ---------------------------------------------------------------------------------------------
  // Slash menu

  List<ChatSlashCommand> _commands() {
    final l10n = context.l10n;
    final id = widget.conversationId;
    final vision = ref.read(visionCapabilitiesProvider).value;
    final imagesFull =
        vision != null && ref.read(pendingChatImagesProvider(id)).length >= vision.maxImages;
    return [
      ChatSlashCommand(
        keyword: 'plan',
        label: l10n.chatPlanMenuItem,
        icon: Icons.checklist,
        run: () => showChatPlanSheet(context, id),
      ),
      if (vision != null && vision.canAttach && !imagesFull)
        ChatSlashCommand(
          keyword: 'image',
          label: l10n.chatAttachImage,
          icon: Icons.image_outlined,
          run: () => attachChatImages(context, ref, id, vision, pickFiles: AttachImageButton.platformPick),
        ),
      ChatSlashCommand(
        keyword: 'document',
        label: l10n.chatAttachDocument,
        icon: Icons.note_add_outlined,
        run: () => _documentButton.currentState?.attach(),
      ),
      ChatSlashCommand(
        keyword: 'model',
        label: l10n.chatSlashModel,
        icon: Icons.memory,
        run: () => showChatModelSheet(context, id, coding: widget.agentId == kEngineerAgentId),
      ),
      ChatSlashCommand(
        keyword: 'sources',
        label: l10n.chatSlashSources,
        icon: Icons.tune,
        run: () => showChatSettingsSheet(context, id),
      ),
      ChatSlashCommand(
        keyword: 'repo',
        label: l10n.chatSlashRepo,
        icon: Icons.folder_outlined,
        run: () => showChatRepoSheet(context, id),
      ),
      ChatSlashCommand(
        keyword: 'shortcuts',
        label: l10n.shortcutsTitle,
        icon: Icons.keyboard_outlined,
        run: () => showShortcutReference(context),
      ),
    ];
  }

  /// The commands the field asks for now, or none when the menu is closed.
  List<ChatSlashCommand> _slashMatches({required bool fieldEnabled, required bool isStreaming}) {
    final text = widget.controller.text;
    if (!fieldEnabled || isStreaming || text == _slashDismissedFor) return const [];
    return matchSlashCommands(text, _commands());
  }

  void _runCommand(ChatSlashCommand command) {
    widget.controller.clear();
    _slashSelected = 0;
    command.run();
  }

  // ---------------------------------------------------------------------------------------------
  // Prompt history

  Future<void> _recall(int step) async {
    final id = widget.conversationId;
    final history = _history ??= await ref.read(chatRepositoryProvider).recentUserPrompts(id);
    if (!mounted || id != widget.conversationId || history.isEmpty) return;
    final next = (_historyIndex + step).clamp(-1, history.length - 1);
    if (next == _historyIndex) return;
    if (_historyIndex == -1) _draft = widget.controller.text;
    _historyIndex = next;
    _shown = next == -1 ? null : history[next];
    _setText(next == -1 ? _draft : history[next]);
  }

  KeyEventResult _onKey(KeyEvent event, {required bool fieldEnabled, required bool isStreaming}) {
    if (!fieldEnabled || event is KeyUpEvent) return KeyEventResult.ignored;
    final value = widget.controller.value;
    if (value.composing.isValid && !value.composing.isCollapsed) return KeyEventResult.ignored;
    if (HardwareKeyboard.instance.isShiftPressed ||
        HardwareKeyboard.instance.isControlPressed ||
        HardwareKeyboard.instance.isAltPressed ||
        HardwareKeyboard.instance.isMetaPressed) {
      return KeyEventResult.ignored;
    }
    final key = event.logicalKey;
    final up = key == LogicalKeyboardKey.arrowUp;
    final down = key == LogicalKeyboardKey.arrowDown;

    final matches = _slashMatches(fieldEnabled: fieldEnabled, isStreaming: isStreaming);
    if (matches.isNotEmpty) {
      final selected = _slashSelected.clamp(0, matches.length - 1);
      if (up || down) {
        setState(() => _slashSelected = (selected + (down ? 1 : -1)) % matches.length);
        return KeyEventResult.handled;
      }
      if (event is KeyDownEvent &&
          (key == LogicalKeyboardKey.enter || key == LogicalKeyboardKey.numpadEnter || key == LogicalKeyboardKey.tab)) {
        _runCommand(matches[selected]);
        return KeyEventResult.handled;
      }
      if (event is KeyDownEvent && key == LogicalKeyboardKey.escape) {
        setState(() => _slashDismissedFor = value.text);
        return KeyEventResult.handled;
      }
      return KeyEventResult.ignored;
    }

    if (!value.selection.isCollapsed) return KeyEventResult.ignored;
    if (up && (value.text.isEmpty || _historyIndex >= 0)) {
      _recall(1);
      return KeyEventResult.handled;
    }
    if (down && _historyIndex >= 0) {
      _recall(-1);
      return KeyEventResult.handled;
    }
    return KeyEventResult.ignored;
  }

  // ---------------------------------------------------------------------------------------------
  // Sending and the queue

  /// Enter or Send: runs a slash command, queues while a reply streams, or sends.
  void _submit({required bool isStreaming, required bool fieldEnabled}) {
    final matches = _slashMatches(fieldEnabled: fieldEnabled, isStreaming: isStreaming);
    if (matches.isNotEmpty) {
      _runCommand(matches[_slashSelected.clamp(0, matches.length - 1)]);
      return;
    }
    if (ref.read(chatComposerBusyProvider(widget.conversationId))) {
      _queue();
      return;
    }
    widget.onSend();
  }

  void _queue() {
    final text = widget.controller.text;
    if (text.trim().isEmpty) return;
    ref.read(chatMessageQueueProvider(widget.conversationId).notifier).queue(text);
    widget.controller.clear();
    _forgetHistory();
  }

  /// The reply the queue waited for has ended: send the queued message only if that reply
  /// finished on its own and the field is still empty; otherwise keep it for the person.
  Future<void> _onTurnEnded() async {
    final id = widget.conversationId;
    final queue = ref.read(chatMessageQueueProvider(id).notifier);
    final queued = ref.read(chatMessageQueueProvider(id));
    final replyId = _replyId;
    _replyId = null;
    if (queued == null || queued.held) return;
    final reply = replyId == null ? null : await ref.read(chatRepositoryProvider).messageById(replyId);
    if (!mounted || id != widget.conversationId) return;
    if (!identical(ref.read(chatMessageQueueProvider(id)), queued)) return;
    if (ref.read(chatComposerBusyProvider(id))) return;
    if (!widget.enabled || !replyFinishedCleanly(reply, DateTime.now()) || widget.controller.text.trim().isNotEmpty) {
      queue.hold();
      return;
    }
    _sendQueued(queued);
  }

  void _sendQueued(QueuedChatMessage queued) {
    if (widget.controller.text.trim().isNotEmpty) return;
    final taken = ref.read(chatMessageQueueProvider(widget.conversationId).notifier).take(queued);
    if (taken == null) return;
    // Through the screen's own send, which reads the field: if it declines (consent not given),
    // the text stays in the field rather than being lost.
    _setText(taken.text);
    widget.onSend();
  }

  void _editQueued(QueuedChatMessage queued) {
    final taken = ref.read(chatMessageQueueProvider(widget.conversationId).notifier).take(queued);
    if (taken == null) return;
    final existing = widget.controller.text;
    _setText(existing.trim().isEmpty ? taken.text : '$existing\n${taken.text}');
  }

  @override
  Widget build(BuildContext context) {
    final id = widget.conversationId;
    final chat = ref.watch(chatViewModelProvider);
    final streamingId = ref.watch(streamingMessageIdProvider(id));
    final isStreaming = streamingId != null;
    if (streamingId != null) _replyId = streamingId;
    final locked = !widget.enabled || chat.composerLocked(id, isStreaming: isStreaming);
    final queued = ref.watch(chatMessageQueueProvider(id));
    final busy = ref.watch(chatComposerBusyProvider(id));
    ref.listen<bool>(chatComposerBusyProvider(id), (previous, next) {
      if (next) {
        _forgetHistory();
      } else if (previous == true) {
        _onTurnEnded();
      }
    });
    final (personaLabel, _) = personaDisplay(widget.agentId);
    if (kIsWeb) InputModeTracker.instance.ensureStarted();

    // Rebuilds when the input mode flips (a finger after a mouse, or a physical key seen), since
    // Enter's meaning, the hint under it and the keyboard's action key all follow it.
    return ListenableBuilder(
      listenable: InputModeTracker.instance,
      builder: (context, _) => _buildComposer(
        context,
        locked: locked,
        isStreaming: isStreaming,
        busy: busy,
        queued: queued,
        personaLabel: personaLabel,
      ),
    );
  }

  Widget _buildComposer(
    BuildContext context, {
    required bool locked,
    required bool isStreaming,
    required bool busy,
    required QueuedChatMessage? queued,
    required String personaLabel,
  }) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final id = widget.conversationId;
    final enterSends = enterSendsMessage(width: MediaQuery.of(context).size.width, isWeb: widget.isWeb);
    // While a reply streams the field stays open for the next message, which is queued; one
    // queued message at a time, so a second waits until the first is sent, edited or removed.
    final fieldEnabled = widget.enabled && queued == null && (!locked || isStreaming);

    final String hint;
    if (queued != null) {
      hint = l10n.chatQueuedFieldHint;
    } else if (isStreaming && widget.enabled) {
      // On a phone the long hint wrapped over four lines in the narrow field while a reply ran.
      hint = widget.isMobile ? l10n.chatComposerQueueHintShort : l10n.chatComposerQueueHint(personaLabel);
    } else if (locked && widget.enabled) {
      // "Waiting" only while a reply is on the way, not when sending is off.
      hint = l10n.chatComposerWaiting(personaLabel);
    } else {
      hint = enterSends ? l10n.chatComposerHint(personaLabel) : l10n.chatComposerHintShort(personaLabel);
    }

    if (widget.engineerStyle) {
      return _engineerComposer(
        context,
        hint: hint,
        locked: locked,
        isStreaming: isStreaming,
        busy: busy,
        queued: queued,
        fieldEnabled: fieldEnabled,
        enterSends: enterSends,
      );
    }

    final pill = widget.pill;
    return Container(
      // Phones give the conversation the room.
      padding: pill
          ? EdgeInsets.symmetric(
              horizontal: widget.isMobile ? AuraSpacing.md : AuraSpacing.xl,
              vertical: AuraSpacing.sm,
            )
          : EdgeInsets.all(widget.isMobile ? AuraSpacing.md : AuraSpacing.xl),
      decoration: pill
          ? null
          : BoxDecoration(border: Border(top: BorderSide(color: palette.border, width: 1))),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (queued != null)
            _QueuedMessageBar(
              queued: queued,
              waiting: busy,
              onSendNow: widget.enabled && !busy ? () => _sendQueued(queued) : null,
              onEdit: () => _editQueued(queued),
              onRemove: () => ref.read(chatMessageQueueProvider(id).notifier).clear(),
            ),
          ValueListenableBuilder<TextEditingValue>(
            valueListenable: widget.controller,
            builder: (context, _, _) {
              final matches = _slashMatches(fieldEnabled: fieldEnabled, isStreaming: isStreaming);
              if (matches.isEmpty) return const SizedBox.shrink();
              return ChatSlashMenu(
                commands: matches,
                selected: _slashSelected.clamp(0, matches.length - 1),
                onRun: _runCommand,
              );
            },
          ),
          if (pill || widget.alwaysShowSettings) ...[
            ChatSettingsRow(conversationId: id, enabled: !locked),
            const SizedBox(height: AuraSpacing.sm),
          ],
          // The skill picked for this chat (Use this skill), with Remove.
          ChatSkillChip(conversationId: id, enabled: !locked),
          ChatFilesUploadingStrip(conversationId: id),
          PendingImagesStrip(conversationId: id, enabled: !locked),
          if (ref.watch(pendingChatImagesProvider(id)).isNotEmpty) const SizedBox(height: AuraSpacing.sm),
          // ADR-085: "Running on your approval" while a turn runs in a mode other than Ask first,
          // then the chat's permission mode. Both take no room on a server without permissions.
          PermissionRunningBanner(conversationId: id),
          PermissionComposerRow(conversationId: id, enabled: !locked),
          _PillFrame(
            child: Row(
              // Send stays at the bottom edge as the field grows to several lines.
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                // The settings now sit above the box (or behind the header's settings button), so
                // the only control before the field is the + menu: images and documents.
                _CompactOnPhone(
                  compact: widget.isMobile,
                  child: ChatAddMenu(
                    conversationId: id,
                    enabled: !locked,
                    documentKey: _documentButton,
                    onCreateImage: _startImageRequest,
                  ),
                ),
                Expanded(
                  // Arabic typed into an English app reads right-to-left, and English or code typed
                  // into an Arabic app left-to-right: the field follows its own first strong letter.
                  child: ValueListenableBuilder<TextEditingValue>(
                    valueListenable: widget.controller,
                    builder: (context, value, _) => EnterToSend(
                      controller: widget.controller,
                      enabled: fieldEnabled && enterSends,
                      onSend: () => _submit(isStreaming: isStreaming, fieldEnabled: fieldEnabled),
                      child: Focus(
                        canRequestFocus: false,
                        skipTraversal: true,
                        onKeyEvent: (_, event) => _onKey(event, fieldEnabled: fieldEnabled, isStreaming: isStreaming),
                        child: TextField(
                          key: const ValueKey('chat-composer-field'),
                          controller: widget.controller,
                          textDirection: directionOfText(value.text) ?? Directionality.of(context),
                          enabled: fieldEnabled,
                          // A prompt can run to several paragraphs (pasted code, a spec): the field
                          // grows to six lines and then scrolls. Where Enter sends, Shift+Enter
                          // breaks the line; elsewhere Enter breaks it and Send sends.
                          minLines: 1,
                          maxLines: 6,
                          keyboardType: TextInputType.multiline,
                          textInputAction: enterSends ? TextInputAction.send : TextInputAction.newline,
                          decoration: InputDecoration(
                            hintText: hint,
                            // A hint never wraps: one line, cut with an ellipsis if it must be.
                            hintMaxLines: 1,
                            // The box is the border.
                            border: InputBorder.none,
                            enabledBorder: InputBorder.none,
                            focusedBorder: InputBorder.none,
                            disabledBorder: InputBorder.none,
                            filled: false,
                          ),
                          style: TextStyle(color: palette.textPrimary),
                        ),
                      ),
                    ),
                  ),
                ),
                // One button on the right: the mic while the box is empty, Send once something is
                // typed or an image waits, and Stop while a reply streams. While a reply streams
                // and text is typed, Queue sits before Stop.
                ValueListenableBuilder<TextEditingValue>(
                  valueListenable: widget.controller,
                  builder: (context, value, _) {
                    final hasText = value.text.trim().isNotEmpty;
                    final hasImages = ref.watch(pendingChatImagesProvider(id)).isNotEmpty;
                    final showMic = !isStreaming && !hasText && !hasImages && voiceNoteAvailable();
                    return Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        if (isStreaming && fieldEnabled && hasText)
                          IconButton(
                            key: const ValueKey('chat-queue-button'),
                            tooltip: l10n.chatQueueButton,
                            icon: Icon(Icons.schedule_send_outlined, color: palette.textSecondary),
                            onPressed: _queue,
                          ),
                        if (showMic)
                          VoiceRecorderButton(
                            key: const ValueKey('chat-voice-button'),
                            enabled: !locked,
                            onTranscribed: (text) {
                              final existing = widget.controller.text;
                              _setText(existing.isEmpty ? text : '$existing $text');
                            },
                          )
                        else ...[
                          const SizedBox(width: AuraSpacing.xs),
                          Container(
                            // A round Send in the accent, at the end of the box.
                            decoration: BoxDecoration(color: palette.brand, shape: BoxShape.circle),
                            // While a response streams, Send becomes Stop: it unlocks the chat at
                            // once and keeps whatever text already arrived (F-31).
                            child: isStreaming
                                ? IconButton(
                                    key: const ValueKey('chat-stop-button'),
                                    tooltip: l10n.chatStopGenerating,
                                    icon: Icon(Icons.stop_rounded, color: palette.onBrand),
                                    onPressed: () => ref.read(chatRepositoryProvider).stopStreaming(id),
                                  )
                                : IconButton(
                                    key: const ValueKey('chat-send-button'),
                                    tooltip: l10n.chatSend,
                                    icon: Icon(Icons.arrow_upward, color: palette.onBrand),
                                    onPressed: locked || queued != null
                                        ? null
                                        : () => _submit(isStreaming: false, fieldEnabled: fieldEnabled),
                                  ),
                          ),
                        ],
                      ],
                    );
                  },
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

extension on _ChatComposerState {
  /// The same composer in the Code look: everything above the field stays above it, and the
  /// field, its controls and Send/Stop sit in [EngineerComposer]'s pill.
  Widget _engineerComposer(
    BuildContext context, {
    required String hint,
    required bool locked,
    required bool isStreaming,
    required bool busy,
    required QueuedChatMessage? queued,
    required bool fieldEnabled,
    required bool enterSends,
  }) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final id = widget.conversationId;
    return EngineerComposer(
      controller: widget.controller,
      hintText: hint,
      enabled: fieldEnabled,
      fieldKey: const ValueKey('chat-composer-field'),
      textInputAction: enterSends ? TextInputAction.send : TextInputAction.newline,
      footer: widget.footer,
      safeArea: false,
      above: [
        if (queued != null)
          _QueuedMessageBar(
            queued: queued,
            waiting: busy,
            onSendNow: widget.enabled && !busy ? () => _sendQueued(queued) : null,
            onEdit: () => _editQueued(queued),
            onRemove: () => ref.read(chatMessageQueueProvider(id).notifier).clear(),
          ),
        ValueListenableBuilder<TextEditingValue>(
          valueListenable: widget.controller,
          builder: (context, _, _) {
            final matches = _slashMatches(fieldEnabled: fieldEnabled, isStreaming: isStreaming);
            if (matches.isEmpty) return const SizedBox.shrink();
            return ChatSlashMenu(
              commands: matches,
              selected: _slashSelected.clamp(0, matches.length - 1),
              onRun: _runCommand,
            );
          },
        ),
        ChatFilesUploadingStrip(conversationId: id),
        PendingImagesStrip(conversationId: id, enabled: !locked),
        if (ref.watch(pendingChatImagesProvider(id)).isNotEmpty) const SizedBox(height: AuraSpacing.sm),
        PermissionRunningBanner(conversationId: id),
      ],
      leading: [
        ContextOptionsButton(enabled: !locked, conversationId: id),
        // ADR-085: the chat's permission mode, icon only in this row of small buttons.
        PermissionModeChip(conversationId: id, enabled: !locked, compact: true),
        ChatModelChip(
          conversationId: id, enabled: !locked, compact: true, coding: widget.agentId == kEngineerAgentId,
        ),
        AttachImageButton(conversationId: id, enabled: !locked),
        AttachDocumentButton(key: _documentButton, enabled: !locked),
      ],
      fieldWrapper: (field) => EnterToSend(
        controller: widget.controller,
        enabled: fieldEnabled && enterSends,
        onSend: () => _submit(isStreaming: isStreaming, fieldEnabled: fieldEnabled),
        child: Focus(
          canRequestFocus: false,
          skipTraversal: true,
          onKeyEvent: (_, event) => _onKey(event, fieldEnabled: fieldEnabled, isStreaming: isStreaming),
          child: field,
        ),
      ),
      trailing: [
        if (voiceNoteAvailable())
          VoiceRecorderButton(
            enabled: !locked,
            onTranscribed: (text) {
              final existing = widget.controller.text;
              _setText(existing.isEmpty ? text : '$existing $text');
            },
          ),
        if (isStreaming && fieldEnabled)
          ValueListenableBuilder<TextEditingValue>(
            valueListenable: widget.controller,
            builder: (context, value, _) => value.text.trim().isEmpty
                ? const SizedBox.shrink()
                : IconButton(
                    key: const ValueKey('chat-queue-button'),
                    tooltip: l10n.chatQueueButton,
                    icon: Icon(Icons.schedule_send_outlined, color: palette.textSecondary),
                    onPressed: _queue,
                  ),
          ),
      ],
      // While a response streams, Send becomes Stop (F-31), as in the chat look.
      onStop: isStreaming ? () => ref.read(chatRepositoryProvider).stopStreaming(id) : null,
      stopKey: const ValueKey('chat-stop-button'),
      onSend: locked || queued != null ? null : () => _submit(isStreaming: false, fieldEnabled: fieldEnabled),
    );
  }
}

/// The rounded box around the composer's row: + on the start side, the field, then the mic and a
/// round Send on the end side. Drawn in an empty chat and in a running one alike.
class _PillFrame extends StatelessWidget {
  const _PillFrame({required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Container(
      key: const ValueKey('chat-composer-pill'),
      padding: const EdgeInsets.all(AuraSpacing.sm),
      decoration: BoxDecoration(
        color: palette.surface,
        border: Border.all(color: palette.border),
        borderRadius: BorderRadius.circular(AuraRadius.xl),
      ),
      child: child,
    );
  }
}

/// The queued message above the field: what it is, whether it is still waiting for the reply or
/// was held back, and Send now, Edit and Remove. It never says the message was sent.
class _QueuedMessageBar extends StatelessWidget {
  const _QueuedMessageBar({
    required this.queued,
    required this.waiting,
    required this.onSendNow,
    required this.onEdit,
    required this.onRemove,
  });

  final QueuedChatMessage queued;
  final bool waiting;
  final VoidCallback? onSendNow;
  final VoidCallback onEdit;
  final VoidCallback onRemove;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final status = waiting
        ? l10n.chatQueuedWaiting
        : (queued.held ? l10n.chatQueuedHeld : l10n.chatQueuedNotSent);
    return Container(
      key: const ValueKey('chat-queued-message'),
      margin: const EdgeInsets.only(bottom: AuraSpacing.sm),
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        border: Border.all(color: queued.held ? palette.warning : palette.border),
        borderRadius: BorderRadius.circular(AuraRadius.md),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(
                queued.held ? Icons.pause_circle_outline : Icons.schedule_send_outlined,
                size: 18,
                color: queued.held ? palette.warning : palette.textSecondary,
              ),
              const SizedBox(width: AuraSpacing.sm),
              Expanded(
                child: Text(
                  status,
                  key: const ValueKey('chat-queued-status'),
                  style: TextStyle(color: palette.textSecondary, fontSize: 13),
                ),
              ),
            ],
          ),
          const SizedBox(height: AuraSpacing.xs),
          Text(
            queued.text,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            textDirection: directionOfText(queued.text) ?? Directionality.of(context),
            style: TextStyle(color: palette.textPrimary),
          ),
          Wrap(
            spacing: AuraSpacing.sm,
            children: [
              if (!waiting)
                TextButton(
                  key: const ValueKey('chat-queued-send-now'),
                  onPressed: onSendNow,
                  child: Text(l10n.chatQueuedSendNow),
                ),
              TextButton(key: const ValueKey('chat-queued-edit'), onPressed: onEdit, child: Text(l10n.chatQueuedEdit)),
              TextButton(
                key: const ValueKey('chat-queued-remove'),
                onPressed: onRemove,
                child: Text(l10n.chatQueuedRemove),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Knowledge, Memory and Tools for the next turn, folded into one menu in the input row (audit F5).
/// They used to be three chips above the field, always on screen, which made the composer three
/// rows tall on a phone for settings most turns never change. A dot on the button says when one
/// of them is off, so a turn that will not search knowledge is still visible before sending.
///
/// With a [conversationId] the menu also opens the plan sheet (plan mode and definition of done,
/// `chat_plan_sheet.dart`); the dot then also says when this chat is not on Automatic or has a
/// definition of done waiting for its next message.
class ContextOptionsButton extends ConsumerWidget {
  const ContextOptionsButton({super.key, required this.enabled, this.conversationId, this.labelled = false});

  final bool enabled;
  final String? conversationId;

  /// Drawn as a chip that says "Sources & tools" (the settings row above the box) rather than
  /// a bare icon (the Code screens' box).
  final bool labelled;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final chat = ref.watch(chatViewModelProvider);
    final vm = ref.read(chatViewModelProvider.notifier);
    final id = conversationId;
    final planChanged = id != null && !ref.watch(chatPlanChoiceProvider(id)).isAutomatic;
    final anyOff = !chat.useRag || !chat.useMemory || !chat.useTools;

    return MenuAnchor(
      menuChildren: [
        CheckboxMenuButton(
          key: const ValueKey('chat-option-knowledge'),
          value: chat.useRag,
          onChanged: (v) => vm.setUseRag(v ?? true),
          child: Text(l10n.chatToggleKnowledge),
        ),
        CheckboxMenuButton(
          key: const ValueKey('chat-option-memory'),
          value: chat.useMemory,
          onChanged: (v) => vm.setUseMemory(v ?? true),
          child: Text(l10n.chatToggleMemory),
        ),
        CheckboxMenuButton(
          key: const ValueKey('chat-option-tools'),
          value: chat.useTools,
          onChanged: (v) => vm.setUseTools(v ?? true),
          child: Text(l10n.chatToggleTools),
        ),
        if (id != null)
          MenuItemButton(
            key: const ValueKey('chat-option-plan'),
            leadingIcon: const Icon(Icons.checklist, size: 18),
            onPressed: () => showChatPlanSheet(context, id),
            child: Text(l10n.chatPlanMenuItem),
          ),
      ],
      builder: (context, controller, _) => labelled
          ? Tooltip(
              message: l10n.chatSourcesAndTools,
              child: ActionChip(
                key: const ValueKey('chat-options-button'),
                avatar: Badge(
                  isLabelVisible: anyOff || planChanged,
                  smallSize: 8,
                  backgroundColor: palette.warning,
                  child: Icon(Icons.tune, size: 16, color: palette.textSecondary),
                ),
                label: Text(l10n.chatSourcesChip),
                onPressed: enabled ? () => controller.isOpen ? controller.close() : controller.open() : null,
              ),
            )
          : IconButton(
              key: const ValueKey('chat-options-button'),
              tooltip: l10n.chatSourcesAndTools,
              onPressed: enabled ? () => controller.isOpen ? controller.close() : controller.open() : null,
              icon: Badge(
                isLabelVisible: anyOff || planChanged,
                smallSize: 8,
                backgroundColor: palette.warning,
                child: Icon(Icons.tune, color: palette.textSecondary),
              ),
            ),
    );
  }
}

/// Draws the [IconButton]s in [child] with compact density and tighter padding when [compact].
class _CompactOnPhone extends StatelessWidget {
  const _CompactOnPhone({required this.compact, required this.child});

  final bool compact;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (!compact) return child;
    return IconButtonTheme(
      data: IconButtonThemeData(
        style: IconButton.styleFrom(
          visualDensity: VisualDensity.compact,
          padding: const EdgeInsets.all(8),
          minimumSize: const Size(40, 40),
          tapTargetSize: MaterialTapTargetSize.shrinkWrap,
        ),
      ),
      child: child,
    );
  }
}
