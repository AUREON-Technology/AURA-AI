// The + button at the start of the chat box, and the one sheet it opens: Camera, Photos and Files
// on top, then create an image, a skill, the repository, and the two switches that say what this
// chat may draw on. Each used to sit somewhere else: the + menu, a row of chips above the box, the
// header's settings sheet and the Skills page.

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/chat_files/chat_files.dart';
import 'package:aura_client/core/ai/chat_repo_choice.dart';
import 'package:aura_client/core/ai/chat_skill_choice.dart';
import 'package:aura_client/core/ai/chat_sources_choice.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/platform/web_capabilities.dart';
import 'package:aura_client/features/chat/data/phone_photos.dart';
import 'package:aura_client/features/generated_files/data/generated_files_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'chat_document_upload.dart';
import 'chat_files_widgets.dart';
import 'chat_image_attachments.dart';
import 'chat_panel.dart';
import 'chat_repo_picker.dart';

/// What the sheet was closed to do. The switches act inside it.
enum _Add { camera, photos, files, createImage, skill, repository }

/// Whether anything set in the sheet differs from an untouched chat: the + button shows a dot then.
bool chatAddSheetChanged(WidgetRef ref, String conversationId) {
  final sources = ref.watch(chatSourcesChoiceProvider(conversationId));
  return !sources.documents || !sources.memory || ref.watch(chatRepoChoiceProvider(conversationId)) != null;
}

class ChatAddMenu extends ConsumerStatefulWidget {
  const ChatAddMenu({
    super.key,
    required this.conversationId,
    required this.enabled,
    this.documentKey,
    this.takePhoto,
    this.pickImages,
    this.pickDocuments,
    this.uploadDocument,
    this.onCreateImage,
    this.pickChatFiles,
    this.withSources = true,
  });

  final String conversationId;
  final bool enabled;

  /// The key of the document uploader inside the menu, so the slash menu can start an upload.
  final GlobalKey<AttachDocumentButtonState>? documentKey;

  /// Seams for tests. Default to the phone's camera and photo picker, the platform's file picker
  /// and the Knowledge uploader.
  final Future<List<PlatformFile>> Function()? takePhoto;
  final Future<List<PlatformFile>> Function()? pickImages;
  final Future<List<PlatformFile>> Function()? pickDocuments;
  final Future<DocumentUploadOutcome> Function(String title, List<int> bytes, String filename)? uploadDocument;

  /// "Create an image": starts a message asking for one. Offered only while the server can make
  /// images (`generated_media.images`), and only where the composer gives this.
  final VoidCallback? onCreateImage;

  /// Seam for tests: the files "Files" attaches to this chat (ADR-082).
  final Future<List<PlatformFile>> Function()? pickChatFiles;

  /// Whether the sheet holds the repository and the two switches. Off in the desktop AI panel,
  /// where the row of chips above the box has them.
  final bool withSources;

  @override
  ConsumerState<ChatAddMenu> createState() => ChatAddMenuState();
}

/// Public so the composer's slash menu can open the same sheet ([open]).
class ChatAddMenuState extends ConsumerState<ChatAddMenu> {
  final _ownDocumentKey = GlobalKey<AttachDocumentButtonState>();

  GlobalKey<AttachDocumentButtonState> get _documents => widget.documentKey ?? _ownDocumentKey;

  Future<void> open() async {
    if (!widget.enabled) return;
    final id = widget.conversationId;
    final choice = await showChatPanel<_Add>(
      context,
      panelKey: const ValueKey('chat-add-panel'),
      builder: (_) => _ChatAddSheet(
        conversationId: id,
        createsImages: widget.onCreateImage != null,
        withSources: widget.withSources,
      ),
    );
    if (choice == null || !mounted) return;
    switch (choice) {
      case _Add.camera:
        await _attachPictures(widget.takePhoto ?? takePhoto);
      case _Add.photos:
        await _attachPictures(widget.pickImages ?? _pickPhotos);
      case _Add.files:
        // ADR-082: a server that keeps files in the chat gets the file there. One that does not
        // takes it into the person's documents, as before.
        if (ref.read(chatFilesCapabilitiesProvider).value?.enabled ?? false) {
          await attachChatFiles(context, ref, id, pickFiles: widget.pickChatFiles);
        } else {
          await _documents.currentState?.attach();
        }
      case _Add.createImage:
        widget.onCreateImage?.call();
      case _Add.skill:
        context.push('/skills');
      case _Add.repository:
        await showChatRepoSheet(context, id);
    }
  }

  /// Shown to the model that sees pictures where there is one. Where there is none, a picture joins
  /// the chat as a file, and the words in it are read.
  Future<void> _attachPictures(Future<List<PlatformFile>> Function() pick) async {
    if (ref.read(visionCapabilitiesProvider).value?.canAttach ?? false) return _attachImages(pick);
    try {
      await attachChatFiles(context, ref, widget.conversationId, pickFiles: pick);
    } on PhotoAccessRefused {
      if (!mounted) return;
      AuraSnackbar.show(context, message: context.l10n.chatCameraUnavailable, kind: AuraSnackbarKind.error);
    }
  }

  Future<List<PlatformFile>> _pickPhotos() {
    if (!isNativePhone()) return AttachImageButton.platformPick();
    final vision = ref.read(visionCapabilitiesProvider).value;
    if (vision == null || !vision.canAttach) {
      final listing = ref.read(chatFilesProvider(widget.conversationId)).value ?? ChatFilesListing.empty;
      return pickPhonePhotos(listing.maxFiles > 0 ? listing.maxFiles - listing.files.length : 1);
    }
    final limit = vision.maxImages;
    return pickPhonePhotos(limit - ref.read(pendingChatImagesProvider(widget.conversationId)).length);
  }

  Future<void> _attachImages(Future<List<PlatformFile>> Function() pick) async {
    final limits = ref.read(visionCapabilitiesProvider).value;
    if (limits == null) return;
    try {
      await attachChatImages(context, ref, widget.conversationId, limits, pickFiles: pick);
    } on PhotoAccessRefused {
      if (!mounted) return;
      AuraSnackbar.show(context, message: context.l10n.chatCameraUnavailable, kind: AuraSnackbarKind.error);
    }
  }

  @override
  Widget build(BuildContext context) {
    // Asked while the box shows, so the sheet opens with its answers already here.
    ref.watch(visionCapabilitiesProvider);
    ref.watch(chatFilesCapabilitiesProvider);
    if (widget.onCreateImage != null) ref.watch(generatedMediaCapabilitiesProvider);
    final palette = AuraPalette.of(context);
    return AttachDocumentButton(
      key: _documents,
      enabled: widget.enabled,
      conversationId: widget.conversationId,
      pickFiles: widget.pickDocuments,
      upload: widget.uploadDocument,
      buttonBuilder: (context, _) => IconButton(
        key: const ValueKey('chat-add-button'),
        tooltip: context.l10n.chatAddMenuTooltip,
        icon: Badge(
          isLabelVisible: widget.withSources && chatAddSheetChanged(ref, widget.conversationId),
          smallSize: 8,
          backgroundColor: palette.warning,
          child: const Icon(Icons.add),
        ),
        onPressed: widget.enabled ? open : null,
      ),
    );
  }
}

class _ChatAddSheet extends ConsumerWidget {
  const _ChatAddSheet({required this.conversationId, required this.createsImages, required this.withSources});

  final String conversationId;
  final bool createsImages;
  final bool withSources;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    void close(_Add choice) => Navigator.of(context).pop(choice);

    final check = ref.watch(visionCapabilitiesProvider);
    final vision = check.value;
    final images = vision != null && vision.canAttach;
    final imagesFull = images && ref.watch(pendingChatImagesProvider(conversationId)).length >= vision.maxImages;
    final checkFailed = check.hasError && !check.isLoading;
    final chatFiles = ref.watch(chatFilesCapabilitiesProvider).value ?? ChatFilesCapabilities.off;
    final chatFull = chatFiles.enabled && (ref.watch(chatFilesProvider(conversationId)).value?.isFull ?? false);
    // Without a model that sees pictures, a photo still goes in as a file.
    final pictures = images || (chatFiles.enabled && chatFiles.anyType);
    final picturesFull = images ? imagesFull : chatFull;
    final makesImages = createsImages && (ref.watch(generatedMediaCapabilitiesProvider).value?.images ?? false);
    final skill = ref.watch(chatSkillChoiceProvider(conversationId));
    final repo = ref.watch(chatRepoChoiceProvider(conversationId));
    final sources = ref.watch(chatSourcesChoiceProvider(conversationId));
    final setSources = ref.read(chatSourcesChoiceProvider(conversationId).notifier).set;

    final notes = [
      if (imagesFull) l10n.chatImageLimitReached,
      if (chatFull)
        l10n.chatFilesFull
      else if (chatFiles.enabled && chatFiles.anyType)
        chatFiles.readsMedia
            ? l10n.chatAddAnyFile(chatFiles.maxMegabytes)
            : l10n.chatAddAnyFileByName(chatFiles.maxMegabytes),
    ];
    return SafeArea(
      child: SingleChildScrollView(
        key: const ValueKey('chat-add-sheet'),
        padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: [
            Row(
              children: [
                for (final (i, tile) in [
                  if (pictures && isNativePhone())
                    _Tile(
                      key: const ValueKey('chat-add-camera'),
                      icon: Icons.photo_camera_outlined,
                      label: l10n.chatAddCamera,
                      onTap: picturesFull ? null : () => close(_Add.camera),
                    ),
                  if (pictures)
                    _Tile(
                      key: const ValueKey('chat-add-image'),
                      icon: Icons.image_outlined,
                      label: l10n.chatAddPhotos,
                      onTap: picturesFull ? null : () => close(_Add.photos),
                    ),
                  _Tile(
                    key: const ValueKey('chat-add-file'),
                    icon: Icons.insert_drive_file_outlined,
                    label: l10n.chatAddFiles,
                    onTap: chatFull ? null : () => close(_Add.files),
                  ),
                ].indexed) ...[
                  if (i > 0) const SizedBox(width: AuraSpacing.sm),
                  Expanded(child: tile),
                ],
              ],
            ),
            for (final note in notes)
              Padding(
                padding: const EdgeInsets.only(top: AuraSpacing.sm),
                child: Text(note, style: TextStyle(fontSize: 13, color: palette.textSecondary)),
              ),
            const SizedBox(height: AuraSpacing.sm),
            if (checkFailed)
              ListTile(
                key: const ValueKey('chat-add-image-retry'),
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.image_not_supported_outlined),
                title: Text(l10n.chatImageCapabilityCheckFailed),
                onTap: () => ref.invalidate(visionCapabilitiesProvider),
              ),
            if (makesImages)
              ListTile(
                key: const ValueKey('chat-add-create-image'),
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.auto_awesome_outlined),
                title: Text(l10n.chatCreateImage),
                onTap: () => close(_Add.createImage),
              ),
            ListTile(
              key: const ValueKey('chat-add-skill'),
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.menu_book_outlined),
              title: Text(l10n.chatAddSkill),
              subtitle: skill == null ? null : Text(skill.label(Localizations.localeOf(context).languageCode)),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => close(_Add.skill),
            ),
            if (withSources) ...[
              ListTile(
                key: const ValueKey('chat-add-repo'),
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.folder_outlined),
                title: Text(l10n.chatRepoChip),
                subtitle: Text(repo ?? l10n.chatRepoNone, textDirection: repo == null ? null : TextDirection.ltr),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => close(_Add.repository),
              ),
              SwitchListTile(
                key: const ValueKey('chat-add-documents'),
                contentPadding: EdgeInsets.zero,
                secondary: const Icon(Icons.inventory_2_outlined),
                title: Text(l10n.chatMyDocuments),
                subtitle: Text(sources.documents ? l10n.chatMyDocumentsOn : l10n.chatSourceOff),
                value: sources.documents,
                onChanged: (on) => setSources(documents: on),
              ),
              SwitchListTile(
                key: const ValueKey('chat-add-memory'),
                contentPadding: EdgeInsets.zero,
                secondary: const Icon(Icons.person_outline),
                title: Text(l10n.chatMyMemory),
                subtitle: Text(sources.memory ? l10n.chatMyMemoryOn : l10n.chatSourceOff),
                value: sources.memory,
                onChanged: (on) => setSources(memory: on),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _Tile extends StatelessWidget {
  const _Tile({super.key, required this.icon, required this.label, required this.onTap});

  final IconData icon;
  final String label;

  /// Null when the chat already holds as many as it may.
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final color = onTap == null ? palette.textDisabled : palette.textPrimary;
    return Semantics(
      button: true,
      enabled: onTap != null,
      child: Material(
        color: palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.lg),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: AuraSpacing.lg, horizontal: AuraSpacing.sm),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(icon, color: color),
                const SizedBox(height: AuraSpacing.sm),
                Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(color: color)),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
