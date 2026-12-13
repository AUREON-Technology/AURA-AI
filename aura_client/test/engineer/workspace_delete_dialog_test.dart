// S1 (audit): deleting a cloud workspace is irreversible, so the confirmation must act ONLY on what
// the dialog returns. AuraDialog never closes itself on confirm; the panel used to set a flag in
// `onConfirm`, which left the dialog open -- and then Keep, the barrier or back still ran destroy().
import 'package:aura_client/core/ai/engineer/engineer_workspaces.dart';
import 'package:aura_client/core/ai/engineer/workspaces_panel.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

final _l10n = AppLocalizationsEn();

class _FakeClient extends EngineerWorkspacesClient {
  _FakeClient(super.ref) : super(httpClient: MockClient((_) async => http.Response('{}', 200)));

  final destroyed = <String>[];

  @override
  Future<EngineerWorkspaceList> list() async => EngineerWorkspaceList(
        enabled: true,
        ttlHours: 72,
        workspaces: [
          EngineerWorkspace(
            id: 'ws1',
            repo: 'acme/app',
            status: 'warm',
            createdAt: DateTime.now(),
            lastActiveAt: DateTime.now(),
            expiresAt: DateTime.now().add(const Duration(days: 3)),
          ),
        ],
      );

  @override
  Future<WorkspaceDiskUsage?> diskUsage(String workspaceId) async => null;

  @override
  Future<bool> destroy(String workspaceId) async {
    destroyed.add(workspaceId);
    return true;
  }
}

void main() {
  late _FakeClient client;

  Future<void> pumpPanel(WidgetTester tester) async {
    tester.view.physicalSize = const Size(800, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          engineerWorkspacesClientProvider.overrideWith((ref) => client = _FakeClient(ref)),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.dark,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const Scaffold(body: SingleChildScrollView(child: EngineerWorkspacesPanel())),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(AuraButton, _l10n.commonDelete));
    await tester.pumpAndSettle();
    expect(find.byType(AuraDialog), findsOneWidget);
  }

  Finder inDialog(String label) => find.descendant(of: find.byType(AuraDialog), matching: find.text(label));

  testWidgets('Delete in the dialog closes it and destroys the workspace exactly once', (tester) async {
    await pumpPanel(tester);

    await tester.tap(inDialog(_l10n.commonDelete));
    await tester.pumpAndSettle();

    expect(find.byType(AuraDialog), findsNothing, reason: 'confirm must close the dialog');
    expect(client.destroyed, ['ws1']);
  });

  testWidgets('Keep destroys nothing', (tester) async {
    await pumpPanel(tester);

    await tester.tap(inDialog(_l10n.coreEngineerWorkspaceKeep));
    await tester.pumpAndSettle();

    expect(find.byType(AuraDialog), findsNothing);
    expect(client.destroyed, isEmpty);
  });

  testWidgets('dismissing by the barrier destroys nothing', (tester) async {
    await pumpPanel(tester);

    await tester.tapAt(const Offset(2, 2));
    await tester.pumpAndSettle();

    expect(find.byType(AuraDialog), findsNothing);
    expect(client.destroyed, isEmpty);
  });

  testWidgets('back destroys nothing', (tester) async {
    await pumpPanel(tester);

    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();

    expect(find.byType(AuraDialog), findsNothing);
    expect(client.destroyed, isEmpty);
  });
}
