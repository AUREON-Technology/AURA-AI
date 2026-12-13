// A person's own agents (audit C7): list, create, edit, duplicate, delete. Each runs on a built-in
// persona and can only narrow it; the chat persona picker lists them after the built-ins.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/features/agents/data/custom_agents_repository.dart';
import 'package:aura_client/features/chat/data/active_agent.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

String riskCeilingLabel(BuildContext context, String ceiling) => switch (ceiling) {
      'PUBLIC' => context.l10n.riskCeilingPublic,
      'PERSONAL' => context.l10n.riskCeilingPersonal,
      'CONFIDENTIAL' => context.l10n.riskCeilingConfidential,
      'SYSTEM' => context.l10n.riskCeilingSystem,
      _ => ceiling,
    };

/// What a failed save says. A taken name is the one refusal a person meets in normal use.
String customAgentErrorMessage(BuildContext context, Object error) {
  if (error is AuraApiError) {
    if (error.statusCode == 409 && error.details['reason'] == 'name') return context.l10n.customAgentNameTaken;
    if (error.statusCode == 409 && error.details['reason'] == 'limit') {
      return context.l10n.customAgentLimit(maxCustomAgents);
    }
  }
  return AuraFailure.from(error).message;
}

class CustomAgentsPage extends ConsumerStatefulWidget {
  const CustomAgentsPage({super.key, this.embedded = false});

  /// True inside a hub's tab (Plan or Library), whose own app bar names the page: no app bar here.
  final bool embedded;

  @override
  ConsumerState<CustomAgentsPage> createState() => _CustomAgentsPageState();
}

class _CustomAgentsPageState extends ConsumerState<CustomAgentsPage> {
  final Set<String> _busy = {};

  void _refresh() {
    ref.invalidate(customAgentsProvider);
    ref.invalidate(agentsProvider); // the chat picker lists them too
  }

  Future<void> _edit({CustomAgent? existing}) async {
    final saved = await showDialog<bool>(
      context: context,
      useRootNavigator: true,
      builder: (_) => CustomAgentEditor(existing: existing),
    );
    if (saved == true) _refresh();
  }

  Future<void> _run(String id, Future<void> Function() action, String done) async {
    setState(() => _busy.add(id));
    try {
      await action();
      _refresh();
      if (mounted) AuraSnackbar.show(context, message: done, kind: AuraSnackbarKind.success);
    } catch (e) {
      if (mounted) {
        AuraSnackbar.show(context, message: customAgentErrorMessage(context, e), kind: AuraSnackbarKind.error);
      }
    } finally {
      if (mounted) setState(() => _busy.remove(id));
    }
  }

  Future<void> _delete(CustomAgent agent) async {
    final l10n = context.l10n;
    final confirmed = await AuraDialog.show<bool>(
      context: context,
      title: l10n.customAgentDeleteTitle(agent.name),
      confirmLabel: l10n.commonDelete,
      cancelLabel: l10n.cancel,
      confirmDestructive: true,
      onConfirm: () => Navigator.of(context, rootNavigator: true).pop(true),
      child: Text(l10n.customAgentDeleteBody, style: Theme.of(context).textTheme.bodyMedium),
    );
    if (confirmed != true || !mounted) return;
    await _run(agent.id, () async {
      await ref.read(customAgentsRepositoryProvider).delete(agent.id);
      // A chat must not keep naming an agent that no longer exists: the server would answer 404.
      ref.read(activeAgentIdProvider.notifier).restoreIfStill(agent.id, 'orchestrator');
    }, l10n.customAgentDeleted);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final agents = ref.watch(customAgentsProvider);
    final atLimit = (agents.value?.length ?? 0) >= maxCustomAgents;
    return Scaffold(
      backgroundColor: palette.background,
      appBar: widget.embedded ? null : AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        title: Text(l10n.customAgentsTitle, style: Theme.of(context).textTheme.headlineMedium),
      ),
      floatingActionButton: agents.hasValue
          ? FloatingActionButton.extended(
              key: const Key('custom-agent-new'),
              onPressed: atLimit ? null : () => _edit(),
              backgroundColor: atLimit ? palette.border : null,
              icon: const Icon(Icons.add),
              label: Text(l10n.customAgentNew),
            )
          : null,
      body: agents.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => Center(
          child: AuraFailureView(failure: AuraFailure.from(e), onRetry: () => ref.invalidate(customAgentsProvider)),
        ),
        data: (rows) => ListView(
          padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, AuraSpacing.lg, AuraSpacing.lg, 96),
          children: [
            Text(l10n.customAgentsExplainer, style: Theme.of(context).textTheme.bodySmall),
            if (atLimit) ...[
              const SizedBox(height: AuraSpacing.sm),
              Text(l10n.customAgentLimit(maxCustomAgents), style: TextStyle(fontSize: 12, color: palette.warning)),
            ],
            const SizedBox(height: AuraSpacing.lg),
            if (rows.isEmpty)
              Text(l10n.customAgentsEmpty, key: const Key('custom-agents-empty'), style: Theme.of(context).textTheme.bodyMedium),
            for (final agent in rows)
              Padding(
                padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
                child: AuraCard(
                  key: Key('custom-agent-${agent.id}'),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Icon(Icons.tune, color: palette.brandOnSurfaceText),
                      const SizedBox(width: AuraSpacing.md),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(agent.name, style: Theme.of(context).textTheme.titleSmall),
                            if (agent.description.isNotEmpty)
                              Text(agent.description, style: Theme.of(context).textTheme.bodySmall),
                            Text(
                              l10n.customAgentBuiltOn(personaDisplay(agent.baseAgent).$1),
                              style: TextStyle(fontSize: 12, color: palette.textSecondary),
                            ),
                          ],
                        ),
                      ),
                      if (_busy.contains(agent.id))
                        const SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2))
                      else
                        PopupMenuButton<String>(
                          key: Key('custom-agent-menu-${agent.id}'),
                          tooltip: l10n.customAgentActions,
                          onSelected: (action) => switch (action) {
                            'edit' => _edit(existing: agent),
                            'clone' => _run(
                                agent.id,
                                () => ref.read(customAgentsRepositoryProvider).clone(agent.id),
                                l10n.customAgentDuplicated,
                              ),
                            _ => _delete(agent),
                          },
                          itemBuilder: (_) => [
                            PopupMenuItem(value: 'edit', child: Text(l10n.customAgentEdit)),
                            PopupMenuItem(value: 'clone', enabled: !atLimit, child: Text(l10n.customAgentDuplicate)),
                            PopupMenuItem(value: 'delete', child: Text(l10n.commonDelete)),
                          ],
                        ),
                    ],
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// Create (no [existing]) or edit one agent. Pops `true` once saved.
class CustomAgentEditor extends ConsumerStatefulWidget {
  const CustomAgentEditor({super.key, this.existing});
  final CustomAgent? existing;

  @override
  ConsumerState<CustomAgentEditor> createState() => _CustomAgentEditorState();
}

class _CustomAgentEditorState extends ConsumerState<CustomAgentEditor> {
  final _name = TextEditingController();
  final _description = TextEditingController();
  final _instruction = TextEditingController();
  String _base = 'orchestrator';
  String? _risk;

  /// The tools switched on. Null: all of the base persona's, the same as sending no list (the server
  /// then follows the base, new tools included). Set the moment one is switched off.
  Set<String>? _tools;
  bool _loading = false;
  bool _saving = false;
  String? _error;

  bool get _editing => widget.existing != null;

  @override
  void initState() {
    super.initState();
    final existing = widget.existing;
    if (existing == null) return;
    _name.text = existing.name;
    _description.text = existing.description;
    _base = existing.baseAgent;
    _risk = existing.riskCeiling;
    _tools = existing.allowedTools?.toSet();
    // The list leaves the instruction out; fetch it before the form can be saved over it.
    _loading = true;
    ref.read(customAgentsRepositoryProvider).get(existing.id).then((full) {
      if (!mounted) return;
      setState(() {
        _instruction.text = full.instruction ?? '';
        _loading = false;
      });
    }, onError: (Object e) {
      if (mounted) {
        setState(() {
          _loading = false;
          _error = customAgentErrorMessage(context, e);
        });
      }
    });
  }

  @override
  void dispose() {
    _name.dispose();
    _description.dispose();
    _instruction.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final l10n = context.l10n;
    final name = _name.text.trim();
    if (name.isEmpty) {
      setState(() => _error = l10n.customAgentNameRequired);
      return;
    }
    final repo = ref.read(customAgentsRepositoryProvider);
    final tools = _tools == null ? null : (_tools!.toList()..sort());
    if (tools != null && tools.length > maxCustomAgentTools) {
      setState(() => _error = l10n.customAgentToolsTooMany(maxCustomAgentTools));
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      if (_editing) {
        await repo.update(
          widget.existing!.id,
          name: name,
          description: _description.text.trim(),
          instruction: _instruction.text.trim(),
          riskCeiling: _risk,
          allowedTools: tools,
        );
      } else {
        await repo.create(
          name: name,
          baseAgent: _base,
          description: _description.text.trim(),
          instruction: _instruction.text.trim(),
          riskCeiling: _risk,
          allowedTools: tools,
        );
      }
      if (!mounted) return;
      AuraSnackbar.show(context, message: l10n.customAgentSaved, kind: AuraSnackbarKind.success);
      Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) {
        setState(() {
          _saving = false;
          _error = customAgentErrorMessage(context, e);
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final builtins = (ref.watch(agentsProvider).value ?? const <AgentInfo>[])
        .where((a) => a.name == null && a.usable && !forbiddenBaseAgents.contains(a.id))
        .map((a) => a.id)
        .toList();
    if (!builtins.contains(_base)) builtins.insert(0, _base);
    final baseLabel = personaDisplay(_base).$1;
    final baseInfo = (ref.watch(agentsProvider).value ?? const <AgentInfo>[])
        .where((a) => a.id == _base && a.name == null)
        .firstOrNull;
    return AlertDialog(
      title: Text(_editing ? l10n.customAgentEditTitle : l10n.customAgentNew),
      content: SizedBox(
        width: 480,
        child: _loading
            ? const SizedBox(height: 120, child: Center(child: CircularProgressIndicator()))
            : SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    AuraTextField(
                      key: const Key('custom-agent-name'),
                      controller: _name,
                      label: l10n.customAgentName,
                      maxLength: maxCustomAgentNameChars,
                      onChanged: (_) => setState(() => _error = null),
                    ),
                    const SizedBox(height: AuraSpacing.sm),
                    AuraTextField(
                      key: const Key('custom-agent-description'),
                      controller: _description,
                      label: l10n.customAgentDescription,
                      maxLength: maxCustomAgentDescriptionChars,
                    ),
                    const SizedBox(height: AuraSpacing.sm),
                    // The base cannot change after creation: the server keeps it fixed.
                    DropdownButtonFormField<String>(
                      key: const Key('custom-agent-base'),
                      initialValue: _base,
                      decoration: InputDecoration(labelText: l10n.customAgentBase),
                      items: [
                        for (final id in builtins) DropdownMenuItem(value: id, child: Text(personaDisplay(id).$1)),
                      ],
                      onChanged: _editing
                          ? null
                          : (v) => setState(() {
                                _base = v ?? _base;
                                _tools = null; // a list names the old base's tools
                              }),
                    ),
                    const SizedBox(height: AuraSpacing.sm),
                    AuraTextField(
                      key: const Key('custom-agent-instruction'),
                      controller: _instruction,
                      label: l10n.customAgentInstruction,
                      hintText: l10n.customAgentInstructionHint,
                      maxLines: 6,
                      maxLength: maxCustomAgentInstructionChars,
                    ),
                    const SizedBox(height: AuraSpacing.sm),
                    DropdownButtonFormField<String?>(
                      key: const Key('custom-agent-risk'),
                      initialValue: _risk,
                      decoration: InputDecoration(labelText: l10n.customAgentRisk),
                      items: [
                        DropdownMenuItem<String?>(value: null, child: Text(l10n.customAgentRiskSameAs(baseLabel))),
                        for (final r in riskCeilings)
                          DropdownMenuItem<String?>(value: r, child: Text(riskCeilingLabel(context, r))),
                      ],
                      onChanged: (v) => setState(() => _risk = v),
                    ),
                    if (baseInfo != null && (baseInfo.availableTools.isNotEmpty || baseInfo.unavailableTools.isNotEmpty))
                      _ToolsSection(
                        available: baseInfo.availableTools,
                        unavailable: baseInfo.unavailableTools,
                        selected: _tools,
                        onChanged: (next) => setState(() {
                          _tools = next;
                          _error = null;
                        }),
                      ),
                    if (_error != null) ...[
                      const SizedBox(height: AuraSpacing.sm),
                      Text(
                        _error!,
                        key: const Key('custom-agent-error'),
                        style: TextStyle(color: AuraPalette.of(context).danger, fontSize: 13),
                      ),
                    ],
                  ],
                ),
              ),
      ),
      actions: [
        TextButton(
          onPressed: _saving ? null : () => Navigator.of(context).pop(false),
          child: Text(l10n.cancel),
        ),
        AuraButton(
          key: const Key('custom-agent-save'),
          label: l10n.accountSave,
          loading: _saving,
          onPressed: _saving || _loading ? null : _save,
        ),
      ],
    );
  }
}

/// The tools of the base persona, each switched on or off (G-21, INT-002). A custom agent can only
/// narrow its base, so a tool the person cannot use here is listed greyed out with why, rather than
/// missing without a word. Null [selected] means every available tool is on.
class _ToolsSection extends StatelessWidget {
  const _ToolsSection({
    required this.available,
    required this.unavailable,
    required this.selected,
    required this.onChanged,
  });

  final List<String> available;
  final List<UnavailableTool> unavailable;
  final Set<String>? selected;
  final ValueChanged<Set<String>?> onChanged;

  bool _on(String name) => selected == null || selected!.contains(name);

  void _toggle(String name, bool on) {
    final next = {...(selected ?? available.toSet())};
    on ? next.add(name) : next.remove(name);
    onChanged(next.containsAll(available) ? null : next);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final on = available.where(_on).length;
    return Padding(
      padding: const EdgeInsets.only(top: AuraSpacing.sm),
      child: ExpansionTile(
        key: const Key('custom-agent-tools'),
        tilePadding: EdgeInsets.zero,
        title: Text(l10n.customAgentToolsTitle(on, available.length)),
        children: [
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: Text(l10n.customAgentToolsHint, style: const TextStyle(fontSize: 13)),
          ),
          if (selected != null)
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: TextButton(
                key: const Key('custom-agent-tools-all'),
                onPressed: () => onChanged(null),
                child: Text(l10n.customAgentToolsAllOn),
              ),
            ),
          for (final name in available)
            CheckboxListTile(
              key: Key('custom-agent-tool-$name'),
              dense: true,
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              title: Text(name, style: const TextStyle(fontSize: 14)),
              value: _on(name),
              onChanged: (v) => _toggle(name, v ?? false),
            ),
          for (final tool in unavailable)
            CheckboxListTile(
              key: Key('custom-agent-tool-unavailable-${tool.name}'),
              dense: true,
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              title: Text(tool.name, style: TextStyle(fontSize: 14, color: palette.textSecondary)),
              subtitle: Text(
                tool.reason == UnavailableTool.notPermitted
                    ? l10n.customAgentToolNotPermitted
                    : l10n.customAgentToolNotSetUp,
                style: const TextStyle(fontSize: 12),
              ),
              value: false,
              onChanged: null,
            ),
        ],
      ),
    );
  }
}
