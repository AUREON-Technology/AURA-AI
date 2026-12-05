import 'package:flutter/material.dart';

/// What the new-session sheet hands back: the first message and the folder on the person's
/// computer it works in, or null for no code.
class NewSessionRequest {
  const NewSessionRequest({required this.message, this.workspaceRoot});

  final String message;
  final String? workspaceRoot;
}

Future<NewSessionRequest?> showNewSessionSheet(BuildContext context) async => null;
