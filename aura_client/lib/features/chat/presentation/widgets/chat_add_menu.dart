// The + button at the start of the chat box. It holds what used to be two separate icons in the
// message row: attach images (only when the gateway can read images) and add a document to
// Knowledge. One button keeps the box narrow on a phone and leaves the field its full width.

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_files/chat_files.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/features/generated_files/data/generated_files_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'chat_document_upload.dart';
import 'chat_files_widgets.dart';
import 'chat_image_attachments.dart';

class ChatAddMenu extends ConsumerWidget {
  const ChatAddMenu({
    super.key,
    required this.conversationId,
    required this.enabled,
    this.documentKey,
    this.pickImages,
    this.pickDocuments,
    this.uploadDocument,
    this.onCreateImage,
    this.pickChatFiles,
  });

  final String conversationId;
  final bool enabled;

  /// The key of the document uploader inside the menu, so the slash menu can start an upload.
  final GlobalKey<AttachDocumentButtonState>? documentKey;

  /// Seams for tests. Default to the platform pickers and the Knowledge uploader.
  final Future<List<PlatformFile>> Function()? pickImages;
  final Future<List<PlatformFile>> Function()? pickDocuments;
  final Future<DocumentUploadOutcome> Function(String title, List<int> bytes, String filename)? uploadDocument;

  /// "Create image": starts a message asking for an image. Offered only while the server can make
  /// images (`generated_media.images`), and only where the composer gives this.
  final VoidCallback? onCreateImage;
  /// Seam for tests: the files "Attach file" attaches to this chat (ADR-082).
  final Future<List<PlatformFile>> Function()? pickChatFiles;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final check = ref.watch(visionCapabilitiesProvider);
    final capabilities = check.value;
    final imagesOffered = capabilities != null && capabilities.canAttach;
    final imagesFull =
        imagesOffered && ref.watch(pendingChatImagesProvider(conversationId)).length >= capabilities.maxImages;
    final checkFailed = check.hasError && !check.isLoading;
    final makesImages =
        onCreateImage != null && (ref.watch(generatedMediaCapabilitiesProvider).value?.images ?? false);
    // ADR-082: a server that keeps files in the chat gets "Attach file" first; one that does not
    // keeps today's menu, where a document goes to Knowledge.
    final chatFiles = ref.watch(chatFilesCapabilitiesProvider).value ?? ChatFilesCapabilities.off;
    final chatFull = chatFiles.enabled && (ref.watch(chatFilesProvider(conversationId)).value?.isFull ?? false);

    return AttachDocumentButton(
      key: documentKey,
      enabled: enabled,
      pickFiles: pickDocuments,
      upload: uploadDocument,
      buttonBuilder: (context, attachDocument) => MenuAnchor(
        menuChildren: [
          if (chatFiles.enabled)
            MenuItemButton(
              key: const ValueKey('chat-add-file'),
              leadingIcon: const Icon(Icons.attach_file),
              onPressed: !enabled || chatFull
                  ? null
                  : () => attachChatFiles(context, ref, conversationId, pickFiles: pickChatFiles),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(chatFull ? l10n.chatFilesFull : l10n.chatAttachFile),
                  Text(l10n.chatAttachFileHint, style: Theme.of(context).textTheme.bodySmall),
                ],
              ),
            ),
          if (imagesOffered)
            MenuItemButton(
              key: const ValueKey('chat-add-image'),
              leadingIcon: const Icon(Icons.image_outlined),
              onPressed: !enabled || imagesFull
                  ? null
                  : () => attachChatImages(
                      context,
                      ref,
                      conversationId,
                      capabilities,
                      pickFiles: pickImages ?? AttachImageButton.platformPick,
                    ),
              child: Text(imagesFull ? l10n.chatImageLimitReached : l10n.chatAttachImage),
            ),
          if (checkFailed)
            MenuItemButton(
              key: const ValueKey('chat-add-image-retry'),
              leadingIcon: const Icon(Icons.image_not_supported_outlined),
              onPressed: enabled ? () => ref.invalidate(visionCapabilitiesProvider) : null,
              child: Text(l10n.chatImageCapabilityCheckFailed),
            ),
          if (makesImages)
            MenuItemButton(
              key: const ValueKey('chat-add-create-image'),
              leadingIcon: const Icon(Icons.auto_awesome_outlined),
              onPressed: enabled ? onCreateImage : null,
              child: Text(l10n.chatCreateImage),
            ),
          MenuItemButton(
            key: const ValueKey('chat-add-document'),
            leadingIcon: const Icon(Icons.note_add_outlined),
            onPressed: attachDocument,
            child: Text(l10n.chatAttachDocument),
          ),
        ],
        builder: (context, controller, _) => IconButton(
          key: const ValueKey('chat-add-button'),
          tooltip: l10n.chatAddMenuTooltip,
          icon: const Icon(Icons.add),
          onPressed: enabled ? () => controller.isOpen ? controller.close() : controller.open() : null,
        ),
      ),
    );
  }
}
