import 'dart:convert';

import 'package:aura_client/core/ai/chat_files/chat_files.dart' show ChatFileMode, chatFileModeFrom;
import 'package:aura_client/core/ai/skills_client.dart' show SkillProposal;
import 'package:aura_client/features/generated_files/data/generated_file.dart';
import 'package:aura_client/features/chat/data/agent_part.dart';
import 'package:aura_client/features/chat/data/context_snapshot.dart';
import 'package:aura_client/features/chat/data/plan_notice.dart';
import 'package:aura_client/features/chat/data/answer_sources.dart';
import 'package:aura_client/features/chat/data/web_look.dart';

/// Persisted extras from a streamed v3 turn (`done` + `step` + `revision`).
class TurnMeta {
  final String? turnId;
  final String? correlationId;
  final double? confidence;
  final bool degraded;
  // Why [degraded] is true: the backend's bounded slugs (`planning_failed`, `tool_failure`,
  // `unbacked_action_claim`, ...), so the row can say what went wrong instead of one generic
  // "reduced mode" line (audit C3). Empty against a backend that does not send them.
  final List<String> degradedReasons;
  final bool needsConfirmation;
  final bool tainted;
  final bool guardsComplete;
  final bool revised;
  final bool searchedButEmpty;
  final Map<String, dynamic>? usage;
  final List<TurnStep> steps;
  final List<PendingToolCall> pendingToolCalls;
  final List<PlanStep> plan;
  // The persona id the backend actually used for this turn. May differ from the persona the
  // client requested if the caller lacked that persona's required capability and
  // AgentRegistry.resolve() silently fell back to the orchestrator -- absent (null) against an
  // un-upgraded backend that doesn't send this field yet.
  final String? resolvedAgent;
  // The agent run this turn recorded (`done.agent_run_id`), so a screen can read or cancel it
  // through `/agents/runs/{id}`. Null with no loop, or against an older backend.
  final String? agentRunId;
  // Why the agent loop stopped (`done.agent_loop.stop_reason`, e.g. `stuck`); null with no loop.
  final String? loopStopReason;
  // Short, bounded notes from the loop's own frames (`stuck:<rule>`, `critic:<n>`,
  // `context_pressure:<percent>`). Client-built; never carries message text.
  final List<String> loopNotes;

  /// What the person sent while this reply was being worked on and the run took in, in order.
  final List<String> steered;
  // Client-side only: the stream ended before `done` -- the user pressed Stop, the connection
  // dropped, or it went idle -- and [Message.content] holds only the partial answer (F-31).
  final bool interrupted;
  // Client-side only (W-10): set from the moment the placeholder reply is saved until the turn
  // settles in this session. A row still carrying it after a restart was cut off by a reload or
  // a closed tab, and startup recovery marks it [interrupted].
  final bool inProgress;
  // Client-side only: the server said its own small model is answering this turn, which takes a
  // minute or two, so the wait can say why. Gone once `done` replaces the meta.
  final bool smallBackup;
  // Client-side only (G-14a): the user answered this turn's held calls (approved or declined),
  // so they are not offered again after a restart and the bubble no longer asks to confirm.
  final bool confirmationResolved;
  // Client-side only (G-14a, WP4): where on the user's computer the turn ran, and whether in its
  // own worktree -- so approving its held calls after a restart resumes it in the same place.
  final String? workspaceRoot;
  final bool desktopTaskIsolation;
  // What the server decided about planning this turn (`done.plan_mode`, ADR-040). Null from a
  // backend that does not send it.
  final PlanModeDecision? planMode;
  // How the run fared against the definition of done the person set (`done.agent_loop.acceptance`,
  // ADR-047). Null when none was sent.
  final AcceptanceResult? acceptance;
  // The skill this turn used (`done.skill`, ADR-076): its name, and where it came from (`library`,
  // `project` or `approved`). Null when none matched, or from an older backend.
  final String? skillName;
  final String? skillOrigin;
  // A skill found online for this request that waits for the person's approval
  // (`done.skill_proposal`). The reply shows a card for it until they answer.
  final SkillProposal? skillProposal;
  // Client-side only: the person approved or dismissed [skillProposal], so its card is not
  // offered again.
  final bool skillProposalResolved;
  // Who the server picked for an automatic turn (`done.route`, ADR-079): the lead agent that
  // answered and any helpers it asked. Null for a turn that named its persona, or from an older
  // backend.
  final TurnRoute? route;
  // How full this turn's context was (2026-12-20), for the chat's context meter. Null from an older
  // backend.
  final ContextSnapshot? contextSnapshot;
  // Which plan allowance was nearly used when this reply came (2026-12-28). Null while there is plenty,
  // or from an older backend.
  final PlanNotice? planNotice;
  // Client-side only: on the reply that carries on a held turn after the person approved its calls,
  // the agent that led the held turn -- so the reply is labelled with it ("<agent> · after your
  // approval") rather than the generic name the resend was asked under.
  final String? continuesAgent;
  // Client-side only: what the model the person picked for this turn is called. Null when AURA
  // chose, so a note about what the answer left out can say whose limit it was.
  final String? pickedModel;
  // Client-side only: on the held turn's own reply, set once the person approved its calls and the
  // server carried the turn on in a new reply below. The plan was not left unfinished.
  final bool continuedBelow;
  // Client-side only: the server-run turn this reply follows (ADR-072), until its `done` frame. A
  // restart picks the run up again from it instead of calling the reply cut off.
  final String? serverRunId;
  // Client-side only: the approvals this reply was asked with, until its `done` frame, so a retry
  // gives the same ones again and never asks for new ones.
  final List<String> approvalIds;
  // Every file this turn made (`done.files`, ADR-084), in order: documents, sheets, charts,
  // images and videos. The bytes stay on the server; the reply draws a card for each. Empty from a
  // turn that made none, or from an older backend.
  final List<GeneratedFile> files;
  // How each of the chat's attached files reached this answer (`done.chat_files`, ADR-082).
  // Empty when the chat has none, or from an older backend.
  final List<TurnChatFile> chatFiles;
  // The answer's sources as readable cards (`done.sources`, 2026-12-20). Empty from an older
  // backend; the bubble then builds them from the citations (answer_sources.dart).
  final List<TurnSource> sources;
  // How long the person waited for the whole reply (`done.elapsed_ms`, 2026-12-24): the steps' own
  // times leave out searching, planning and writing. Null from an older backend.
  final double? elapsedMs;
  // What the turn searched and opened on the web (`done.web`, 2027-01-02). Null when it did not look
  // there, or from an older backend.
  final WebLook? web;

  const TurnMeta({
    this.turnId,
    this.correlationId,
    this.confidence,
    this.degraded = false,
    this.degradedReasons = const [],
    this.needsConfirmation = false,
    this.tainted = false,
    this.guardsComplete = false,
    this.revised = false,
    this.searchedButEmpty = false,
    this.usage,
    this.steps = const [],
    this.pendingToolCalls = const [],
    this.plan = const [],
    this.resolvedAgent,
    this.agentRunId,
    this.loopStopReason,
    this.loopNotes = const [],
    this.steered = const [],
    this.interrupted = false,
    this.inProgress = false,
    this.smallBackup = false,
    this.confirmationResolved = false,
    this.workspaceRoot,
    this.desktopTaskIsolation = false,
    this.planMode,
    this.acceptance,
    this.skillName,
    this.skillOrigin,
    this.skillProposal,
    this.skillProposalResolved = false,
    this.route,
    this.contextSnapshot,
    this.planNotice,
    this.continuesAgent,
    this.pickedModel,
    this.continuedBelow = false,
    this.serverRunId,
    this.approvalIds = const [],
    this.files = const [],
    this.chatFiles = const [],
    this.sources = const [],
    this.elapsedMs,
    this.web,
  });

  /// The ids of the page reads that failed, which [web] already tells in its own words. Empty without
  /// [web]: an answer saved before it keeps its look.
  Set<String> get _webFailures => web == null
      ? const {}
      : {
          for (final s in steps)
            if (s.tool == 'fetch_url' && s.status == 'failed') ?s.stepId,
        };

  /// The plan without the failed page reads that [web] tells.
  List<PlanStep> get planToExplain {
    final told = _webFailures;
    return told.isEmpty ? plan : [for (final s in plan) if (!told.contains(s.id)) s];
  }

  /// [degradedReasons] without a tool failure that was only pages that would not open.
  List<String> get reasonsToExplain {
    final told = _webFailures;
    final onlyPages = told.isNotEmpty &&
        steps.every((s) => s.tool == null || s.status != 'failed' || told.contains(s.stepId));
    return onlyPages ? [for (final r in degradedReasons) if (r != 'tool_failure') r] : degradedReasons;
  }

  /// The files to draw under the answer: the done frame's list, or -- while the turn still runs,
  /// or when it was cut off before `done` -- the files its finished steps reported so far.
  List<GeneratedFile> get displayFiles {
    if (files.isNotEmpty) return files;
    final seen = <String>{};
    return [
      for (final step in steps)
        for (final file in step.files)
          if (seen.add(file.id)) file,
    ];
  }

  /// Whether the reply should still offer the found skill for approval.
  bool get offersSkillProposal => skillProposal != null && !skillProposalResolved;

  bool get showLowConfidence => confidence != null && confidence! < 0.45;

  TurnMeta copyWith({
    String? turnId,
    String? correlationId,
    double? confidence,
    bool? degraded,
    List<String>? degradedReasons,
    bool? needsConfirmation,
    bool? tainted,
    bool? guardsComplete,
    bool? revised,
    bool? searchedButEmpty,
    Map<String, dynamic>? usage,
    List<TurnStep>? steps,
    List<PendingToolCall>? pendingToolCalls,
    List<PlanStep>? plan,
    String? resolvedAgent,
    String? agentRunId,
    String? loopStopReason,
    List<String>? loopNotes,
    List<String>? steered,
    bool? interrupted,
    bool? inProgress,
    bool? smallBackup,
    bool? confirmationResolved,
    String? workspaceRoot,
    bool? desktopTaskIsolation,
    PlanModeDecision? planMode,
    AcceptanceResult? acceptance,
    String? skillName,
    String? skillOrigin,
    SkillProposal? skillProposal,
    bool? skillProposalResolved,
    TurnRoute? route,
    ContextSnapshot? contextSnapshot,
    PlanNotice? planNotice,
    String? continuesAgent,
    String? pickedModel,
    bool? continuedBelow,
    String? serverRunId,
    List<GeneratedFile>? files,
  }) {
    return TurnMeta(
      turnId: turnId ?? this.turnId,
      correlationId: correlationId ?? this.correlationId,
      confidence: confidence ?? this.confidence,
      degraded: degraded ?? this.degraded,
      degradedReasons: degradedReasons ?? this.degradedReasons,
      needsConfirmation: needsConfirmation ?? this.needsConfirmation,
      tainted: tainted ?? this.tainted,
      guardsComplete: guardsComplete ?? this.guardsComplete,
      revised: revised ?? this.revised,
      searchedButEmpty: searchedButEmpty ?? this.searchedButEmpty,
      usage: usage ?? this.usage,
      steps: steps ?? this.steps,
      pendingToolCalls: pendingToolCalls ?? this.pendingToolCalls,
      plan: plan ?? this.plan,
      resolvedAgent: resolvedAgent ?? this.resolvedAgent,
      agentRunId: agentRunId ?? this.agentRunId,
      loopStopReason: loopStopReason ?? this.loopStopReason,
      loopNotes: loopNotes ?? this.loopNotes,
      steered: steered ?? this.steered,
      interrupted: interrupted ?? this.interrupted,
      inProgress: inProgress ?? this.inProgress,
      smallBackup: smallBackup ?? this.smallBackup,
      confirmationResolved: confirmationResolved ?? this.confirmationResolved,
      workspaceRoot: workspaceRoot ?? this.workspaceRoot,
      desktopTaskIsolation: desktopTaskIsolation ?? this.desktopTaskIsolation,
      planMode: planMode ?? this.planMode,
      acceptance: acceptance ?? this.acceptance,
      skillName: skillName ?? this.skillName,
      skillOrigin: skillOrigin ?? this.skillOrigin,
      skillProposal: skillProposal ?? this.skillProposal,
      skillProposalResolved: skillProposalResolved ?? this.skillProposalResolved,
      route: route ?? this.route,
      contextSnapshot: contextSnapshot ?? this.contextSnapshot,
      planNotice: planNotice ?? this.planNotice,
      continuesAgent: continuesAgent ?? this.continuesAgent,
      pickedModel: pickedModel ?? this.pickedModel,
      continuedBelow: continuedBelow ?? this.continuedBelow,
      serverRunId: serverRunId ?? this.serverRunId,
      approvalIds: approvalIds,
      files: files ?? this.files,
      chatFiles: chatFiles,
      sources: sources,
      elapsedMs: elapsedMs,
      web: web,
    );
  }

  Map<String, dynamic> toJson() => {
        'turn_id': turnId,
        'correlation_id': correlationId,
        'confidence': confidence,
        'degraded': degraded,
        if (degradedReasons.isNotEmpty) 'degraded_reasons': degradedReasons,
        'needs_confirmation': needsConfirmation,
        'tainted': tainted,
        'guards_complete': guardsComplete,
        'revised': revised,
        'searched_but_empty': searchedButEmpty,
        'usage': usage,
        'steps': steps.map((s) => s.toJson()).toList(),
        'pending_tool_calls': pendingToolCalls.map((p) => p.toJson()).toList(),
        'plan': plan.map((p) => p.toJson()).toList(),
        'resolved_agent': resolvedAgent,
        'agent_run_id': ?agentRunId,
        'loop_stop_reason': ?loopStopReason,
        if (loopNotes.isNotEmpty) 'loop_notes': loopNotes,
        if (steered.isNotEmpty) 'steered': steered,
        'interrupted': interrupted,
        if (inProgress) 'in_progress': true,
        if (smallBackup) 'small_backup': true,
        if (confirmationResolved) 'confirmation_resolved': true,
        'workspace_root': ?workspaceRoot,
        if (desktopTaskIsolation) 'desktop_task_isolation': true,
        if (planMode != null) 'plan_mode': planMode!.toJson(),
        if (acceptance != null) 'acceptance': acceptance!.toJson(),
        if (skillName != null) 'skill': {'name': skillName, 'origin': ?skillOrigin},
        if (skillProposal != null) 'skill_proposal': skillProposal!.toJson(),
        if (skillProposalResolved) 'skill_proposal_resolved': true,
        if (route != null) 'route': route!.toJson(),
        if (contextSnapshot != null) 'context': contextSnapshot!.toJson(),
        if (planNotice != null) 'plan_notice': planNotice!.toJson(),
        'continues_agent': ?continuesAgent,
        'picked_model': ?pickedModel,
        if (continuedBelow) 'continued_below': true,
        'server_run_id': ?serverRunId,
        if (approvalIds.isNotEmpty) 'approval_ids': approvalIds,
        if (files.isNotEmpty) 'files': [for (final f in files) f.toJson()],
        if (chatFiles.isNotEmpty) 'chat_files': chatFiles.map((f) => f.toJson()).toList(),
        if (sources.isNotEmpty) 'sources': [for (final s in sources) s.toJson()],
        'elapsed_ms': ?elapsedMs,
        if (web != null) 'web': web!.toJson(),
      };

  String encode() => jsonEncode(toJson());

  factory TurnMeta.fromJson(Map<String, dynamic> json) {
    final rawSteps = json['steps'];
    // The two transports disagree on this key: the streamed `done` frame sends
    // `plan_summary` (kernel.py), while the non-streaming `/chat` body sends
    // `plan` (v3.py). Reading only `plan` meant the plan never arrived on the
    // streaming path -- which is the path chat actually uses -- so `plan` was
    // empty in practice for every real turn. Accepting both keeps this working
    // against either transport and against a backend older than this fix.
    final rawPlan = json['plan'] ?? json['plan_summary'];
    return TurnMeta(
      turnId: json['turn_id']?.toString(),
      correlationId: json['correlation_id']?.toString(),
      confidence: _asDouble(json['confidence']),
      degraded: json['degraded'] == true,
      degradedReasons: json['degraded_reasons'] is List
          ? (json['degraded_reasons'] as List).whereType<String>().toList()
          : const [],
      needsConfirmation: _readNeedsConfirmation(json['needs_confirmation']),
      tainted: json['tainted'] == true,
      guardsComplete: json['guards_complete'] == true,
      revised: json['revised'] == true,
      searchedButEmpty: json['searched_but_empty'] == true,
      usage: json['usage'] is Map<String, dynamic>
          ? json['usage'] as Map<String, dynamic>
          : null,
      steps: rawSteps is List
          ? rawSteps
              .whereType<Map>()
              .map((s) => TurnStep.fromJson(Map<String, dynamic>.from(s)))
              .toList()
          : const [],
      pendingToolCalls: json['pending_tool_calls'] is List
          ? (json['pending_tool_calls'] as List)
              .whereType<Map>()
              .map((p) => PendingToolCall.fromJson(Map<String, dynamic>.from(p)))
              .toList()
          : const [],
      plan: rawPlan is List
          ? rawPlan
              .whereType<Map>()
              .map((p) => PlanStep.fromJson(Map<String, dynamic>.from(p)))
              .toList()
          : const [],
      resolvedAgent: json['resolved_agent']?.toString(),
      agentRunId: json['agent_run_id']?.toString(),
      loopStopReason: json['loop_stop_reason']?.toString() ??
          (json['agent_loop'] is Map ? (json['agent_loop'] as Map)['stop_reason']?.toString() : null),
      steered: json['steered'] is List ? [for (final s in json['steered'] as List) s.toString()] : const [],
      loopNotes: json['loop_notes'] is List
          ? (json['loop_notes'] as List).whereType<String>().toList()
          : const [],
      interrupted: json['interrupted'] == true,
      inProgress: json['in_progress'] == true,
      smallBackup: json['small_backup'] == true,
      confirmationResolved: json['confirmation_resolved'] == true,
      workspaceRoot: json['workspace_root']?.toString(),
      desktopTaskIsolation: json['desktop_task_isolation'] == true,
      planMode: json['plan_mode'] is Map
          ? PlanModeDecision.fromJson(Map<String, dynamic>.from(json['plan_mode'] as Map))
          : null,
      // The done frame nests it under `agent_loop`; what this app stores is the result alone.
      acceptance: _readAcceptance(json),
      skillName: json['skill'] is Map ? (json['skill'] as Map)['name']?.toString() : null,
      skillOrigin: json['skill'] is Map ? (json['skill'] as Map)['origin']?.toString() : null,
      skillProposal: json['skill_proposal'] is Map
          ? SkillProposal.fromJson(Map<String, dynamic>.from(json['skill_proposal'] as Map))
          : null,
      skillProposalResolved: json['skill_proposal_resolved'] == true,
      route: TurnRoute.tryParse(json['route']),
      contextSnapshot: ContextSnapshot.tryParse(json['context']),
      planNotice: PlanNotice.tryParse(json['plan_notice']),
      continuesAgent: json['continues_agent']?.toString(),
      pickedModel: json['picked_model']?.toString(),
      continuedBelow: json['continued_below'] == true,
      serverRunId: json['server_run_id']?.toString(),
      approvalIds: json['approval_ids'] is List
          ? (json['approval_ids'] as List).whereType<String>().toList()
          : const [],
      files: GeneratedFile.listFrom(json['files']),
      chatFiles: json['chat_files'] is List
          ? (json['chat_files'] as List)
              .whereType<Map>()
              .map((f) => TurnChatFile.fromJson(Map<String, dynamic>.from(f)))
              .toList()
          : const [],
      sources: TurnSource.listFrom(json['sources']),
      elapsedMs: _asDouble(json['elapsed_ms']),
      web: WebLook.from(json['web']),
    );
  }

  static AcceptanceResult? _readAcceptance(Map<String, dynamic> json) {
    final stored = json['acceptance'];
    if (stored is Map) return AcceptanceResult.fromJson(Map<String, dynamic>.from(stored));
    final loop = json['agent_loop'];
    final nested = loop is Map ? loop['acceptance'] : null;
    return nested is Map ? AcceptanceResult.fromJson(Map<String, dynamic>.from(nested)) : null;
  }

  factory TurnMeta.decode(String? raw) {
    if (raw == null || raw.isEmpty) return const TurnMeta();
    try {
      final decoded = jsonDecode(raw);
      if (decoded is Map<String, dynamic>) return TurnMeta.fromJson(decoded);
      if (decoded is Map) {
        return TurnMeta.fromJson(decoded.map((k, v) => MapEntry(k.toString(), v)));
      }
    } catch (_) {}
    return const TurnMeta();
  }

  static double? _asDouble(Object? value) {
    if (value is num) return value.toDouble();
    return null;
  }

  static bool _readNeedsConfirmation(Object? raw) {
    if (raw == true) return true;
    if (raw is List) return raw.isNotEmpty;
    return false;
  }
}

/// One attached file's part in an answer (`done.chat_files[]`, ADR-082).
class TurnChatFile {
  final String name;
  final ChatFileMode mode;

  /// Why it was left out, when it was not for want of room: `reading`, `failed` or `name_only`.
  final String reason;

  const TurnChatFile({required this.name, required this.mode, this.reason = ''});

  factory TurnChatFile.fromJson(Map<String, dynamic> json) =>
      TurnChatFile(
        name: json['name']?.toString() ?? '',
        mode: chatFileModeFrom(json['mode']),
        reason: json['reason']?.toString() ?? '',
      );

  Map<String, dynamic> toJson() => {
        'name': name,
        'mode': switch (mode) {
          ChatFileMode.whole => 'whole',
          ChatFileMode.parts => 'parts',
          ChatFileMode.leftOut => 'left_out',
          ChatFileMode.unknown => 'unknown',
        },
        if (reason.isNotEmpty) 'reason': reason,
      };
}

/// Who the server picked for an automatic turn (`route`, `RouteDecision.as_dict`, ADR-079).
class TurnRoute {
  const TurnRoute({required this.lead, this.method, this.agents = const []});

  /// The id of the agent that answered: a built-in persona, or `custom:<id>` for the person's own.
  final String lead;

  /// How the lead was picked: `model`, `words`, `sticky`, `words_fallback`, `fallback` or `off`.
  final String? method;

  /// The lead first, then each helper in the order it was asked.
  final List<TurnRouteAgent> agents;

  TurnRouteAgent? get leadAgent => agents.where((a) => a.role == 'lead').firstOrNull;
  List<TurnRouteAgent> get helpers => agents.where((a) => a.role == 'helper').toList();

  Map<String, dynamic> toJson() => {
        'lead': lead,
        'method': ?method,
        'agents': [for (final agent in agents) agent.toJson()],
      };

  static TurnRoute? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final lead = raw['lead']?.toString();
    if (lead == null || lead.isEmpty) return null;
    final agents = raw['agents'];
    return TurnRoute(
      lead: lead,
      method: raw['method']?.toString(),
      agents: agents is List
          ? [
              for (final agent in agents.whereType<Map>())
                if (agent['id'] != null) TurnRouteAgent.fromJson(Map<String, dynamic>.from(agent)),
            ]
          : const [],
    );
  }
}

/// One agent of an automatic turn: the lead, or a helper with the part it was asked to do.
class TurnRouteAgent {
  const TurnRouteAgent({required this.id, this.name, this.role = 'lead', this.status, this.task});

  final String id;
  final String? name;

  /// `lead` or `helper`.
  final String role;

  /// For a helper: `done`, `failed`, `timeout` or `pending`.
  final String? status;

  /// For a helper: the part of the request it was asked to answer.
  final String? task;

  bool get helped => role == 'helper' && status == 'done';

  Map<String, dynamic> toJson() => {
        'id': id,
        'name': ?name,
        'role': role,
        'status': ?status,
        'task': ?task,
      };

  factory TurnRouteAgent.fromJson(Map<String, dynamic> json) => TurnRouteAgent(
        id: json['id'].toString(),
        name: json['name']?.toString(),
        role: json['role']?.toString() ?? 'lead',
        status: json['status']?.toString(),
        task: json['task']?.toString(),
      );
}

/// What the server decided about planning one turn (`done.plan_mode`, `PlanDecision.as_dict`):
/// the mode asked for, the one in force, a bounded reason slug, and whether it planned at all.
class PlanModeDecision {
  const PlanModeDecision({
    this.requested,
    this.effective,
    this.reason,
    this.planned = false,
    this.escalatedFrom,
    this.awaitingApproval = false,
    this.planningFailed = false,
  });

  /// A mode name, `plan: true` / `plan: false` for the legacy flag, or null when none was asked for.
  final String? requested;

  /// `default`, `plan`, `fast`, `review`, `auto` or `resumed`.
  final String? effective;
  final String? reason;
  final bool planned;

  /// Set when the decision moved off the requested mode (`fast` -> `plan`, because the request
  /// asked for an action that a tool could perform).
  final String? escalatedFrom;
  final bool awaitingApproval;
  final bool planningFailed;

  /// A mode this app offers was asked for and the server could not or did not honour it as chosen
  /// -- the only two outcomes worth a line under the answer.
  bool get escalated => escalatedFrom != null && effective != null && effective != escalatedFrom;
  bool get askedForPlanButNone =>
      !planned && (requested == 'plan' || requested == 'review') && (effective == 'plan' || effective == 'review');

  Map<String, dynamic> toJson() => {
        'requested': requested,
        'effective': effective,
        'reason': reason,
        'planned': planned,
        'escalated_from': ?escalatedFrom,
        if (awaitingApproval) 'awaiting_approval': true,
        if (planningFailed) 'planning_failed': true,
      };

  factory PlanModeDecision.fromJson(Map<String, dynamic> json) => PlanModeDecision(
        requested: json['requested']?.toString(),
        effective: json['effective']?.toString(),
        reason: json['reason']?.toString(),
        planned: json['planned'] == true,
        escalatedFrom: json['escalated_from']?.toString(),
        awaitingApproval: json['awaiting_approval'] == true,
        planningFailed: json['planning_failed'] == true,
      );
}

/// The verdict of the acceptance check on a finished run (`agent_loop.acceptance`, ADR-047):
/// counts only, never the criteria's text. The check reads what the run's tools reported, not the
/// answer, so `unverified` means nothing the run produced speaks to it.
class AcceptanceResult {
  const AcceptanceResult({this.status = 'none', this.met = 0, this.unmet = 0, this.unverified = 0});

  /// `met` | `unmet` | `unverified` (| `none`).
  final String status;
  final int met;
  final int unmet;
  final int unverified;

  int get total => met + unmet + unverified;

  Map<String, dynamic> toJson() => {'status': status, 'met': met, 'unmet': unmet, 'unverified': unverified};

  factory AcceptanceResult.fromJson(Map<String, dynamic> json) {
    int count(Object? v) => v is List ? v.length : (v is num ? v.toInt() : 0);
    return AcceptanceResult(
      status: json['status']?.toString() ?? 'none',
      met: count(json['met']),
      unmet: count(json['unmet']),
      unverified: count(json['unverified']),
    );
  }
}

/// A step the turn ended without reporting a final status for (G-14d): shown without a spinner.
const kStepUnfinished = 'unfinished';

class TurnStep {
  final String? stepId;
  final String? kind;
  final String? status;
  final String? label;
  final String? detail;
  final double? elapsedMs;

  /// For a tool step only (UX-TL-01): the tool, what became of the call (`running`, `done`,
  /// `failed`, `refused`, `awaiting_approval`) and, for a failure or refusal, why.
  final String? tool;
  final String? outcome;
  final String? errorKind;

  /// Why the first look in the chat's folder failed (`offline`, `no_answer`), on the `folder` step.
  final String? reason;

  /// What a successful Engineer tool step says about its work: the file, the command (never its
  /// output) and the line counts.
  final String? path;
  final String? command;
  final int? added;
  final int? removed;

  /// The unified diff of a finished file step, from its `diff` block, cut at [kStepDiffMaxChars].
  /// The chat's "Open the change" button shows it.
  final String? diff;

  /// The files a finished file-making step made (`files`, ADR-084): `create_pdf`, `make_file`,
  /// `make_chart`, `create_image`, `make_files_with_code`, `make_video`.
  final List<GeneratedFile> files;

  /// What a test run counted, from its `test` block; null for any other step.
  final StepTests? tests;

  /// The files of one step that changed several (`write_files`), each with its own counts and diff.
  /// Empty for a step that changed one: [path], [added], [removed] and [diff] say it.
  final List<StepFileChange> changes;

  /// The helper agent that does this step, when it is one part of a divided task (ADR-090).
  final AgentPart? part;

  const TurnStep({
    this.stepId,
    this.kind,
    this.status,
    this.label,
    this.detail,
    this.elapsedMs,
    this.tool,
    this.outcome,
    this.errorKind,
    this.reason,
    this.path,
    this.command,
    this.added,
    this.removed,
    this.diff,
    this.files = const [],
    this.tests,
    this.changes = const [],
    this.part,
  });

  /// The same step with another status.
  TurnStep withStatus(String status) => TurnStep(
        stepId: stepId,
        kind: kind,
        status: status,
        label: label,
        detail: detail,
        elapsedMs: elapsedMs,
        tool: tool,
        outcome: outcome,
        errorKind: errorKind,
        reason: reason,
        path: path,
        command: command,
        added: added,
        removed: removed,
        diff: diff,
        files: files,
        tests: tests,
        changes: changes,
        part: part,
      );

  /// This frame of the step, filled in from [earlier] where this one says nothing: a step's
  /// finished frame may not repeat the command or file its running frame named.
  TurnStep mergedOver(TurnStep earlier) => TurnStep(
        stepId: stepId,
        kind: kind ?? earlier.kind,
        status: status,
        label: label ?? earlier.label,
        detail: detail ?? earlier.detail,
        elapsedMs: elapsedMs ?? earlier.elapsedMs,
        tool: tool ?? earlier.tool,
        outcome: outcome ?? earlier.outcome,
        errorKind: errorKind,
        reason: reason,
        path: path ?? earlier.path,
        command: command ?? earlier.command,
        added: added ?? earlier.added,
        removed: removed ?? earlier.removed,
        diff: diff ?? earlier.diff,
        files: files.isNotEmpty ? files : earlier.files,
        tests: tests ?? earlier.tests,
        changes: changes.isNotEmpty ? changes : earlier.changes,
        part: part ?? earlier.part,
      );

  Map<String, dynamic> toJson() => {
        'step_id': stepId,
        'kind': kind,
        'status': status,
        'label': label,
        'detail': detail,
        'elapsed_ms': elapsedMs,
        'tool': ?tool,
        'outcome': ?outcome,
        'error_kind': ?errorKind,
        'reason': ?reason,
        'path': ?path,
        'command': ?command,
        'added': ?added,
        'removed': ?removed,
        'diff': ?diff,
        if (files.isNotEmpty) 'files': [for (final f in files) f.toJson()],
        if (tests != null) 'tests': tests!.toJson(),
        if (changes.isNotEmpty) 'changes': [for (final c in changes) c.toJson()],
        if (part != null) 'part': part!.toJson(),
      };

  /// The counts of a live frame's `test` block; a stored step keeps them under `tests`.
  static StepTests? _testsOf(Map<String, dynamic> json) {
    final blocks = json['blocks'];
    if (blocks is List) {
      for (final block in blocks) {
        if (block is Map && block['type'] == 'test') return StepTests.tryParse(block);
      }
    }
    return StepTests.tryParse(json['tests']);
  }

  /// The files of a live frame that carries more than one `diff` block; a stored step keeps them
  /// under `changes`.
  static List<StepFileChange> _changesOf(Map<String, dynamic> json) {
    final part = json['part'];
    if (part is Map && part['changed'] is List) {
      // A helper's files count as the turn's, like a step of its own that changed several.
      return (part['changed'] as List).map(StepFileChange.tryParse).whereType<StepFileChange>().toList();
    }
    final blocks = json['blocks'];
    final raw = blocks is List
        ? [for (final b in blocks) if (b is Map && b['type'] == 'diff' && b['path'] != null) b]
        : (json['changes'] is List ? json['changes'] as List : const []);
    final found = raw.map(StepFileChange.tryParse).whereType<StepFileChange>().toList();
    return blocks is List && found.length < 2 ? const [] : found;
  }

  /// The command of a live frame's `command` block; a stored step keeps it under `command`.
  static String? _commandOf(Map<String, dynamic> json) {
    final blocks = json['blocks'];
    if (blocks is List) {
      for (final block in blocks) {
        if (block is Map && block['type'] == 'command') return block['command']?.toString();
      }
    }
    return json['command']?.toString();
  }

  /// The diff of a live frame's `diff` block; a stored step keeps it under `diff`.
  static String? _diffOf(Map<String, dynamic> json) {
    String? found;
    final blocks = json['blocks'];
    if (blocks is List) {
      for (final block in blocks) {
        if (block is Map && block['type'] == 'diff') {
          found = block['diff']?.toString();
          break;
        }
      }
    }
    found ??= json['diff']?.toString();
    if (found == null || found.trim().isEmpty) return null;
    return found.length > kStepDiffMaxChars ? found.substring(0, kStepDiffMaxChars) : found;
  }

  /// The step's detail as text. A routing step (ADR-079) sends structured detail: a helper's
  /// is its task, which is what a person reads; the route's is already in its description.
  static String? _detailOf(Map<String, dynamic> json) {
    final detail = json['detail'];
    if (detail is Map) {
      if (json['kind'] == 'route') return null;
      if (json['kind'] == 'agent') return detail['task']?.toString();
    }
    return detail?.toString();
  }

  factory TurnStep.fromJson(Map<String, dynamic> json) {
    return TurnStep(
      stepId: (json['step_id'] ?? json['id'])?.toString(),
      kind: json['kind']?.toString(),
      status: json['status']?.toString(),
      // The backend's `StepEvent.as_dict()` sends the step's text under `description` -- this
      // used to be dropped entirely (only `label`/`name`/`kind` were read), which is why steps
      // were never worth rendering. `label` here is kept for backward compatibility with any
      // already-persisted `TurnStep` JSON that only ever had that key.
      label: (json['description'] ?? json['label'] ?? json['name'] ?? json['kind'])?.toString(),
      detail: _detailOf(json),
      elapsedMs: (json['elapsed_ms'] as num?)?.toDouble(),
      tool: json['tool']?.toString(),
      outcome: json['outcome']?.toString(),
      errorKind: json['error_kind']?.toString(),
      reason: json['reason']?.toString(),
      path: json['path']?.toString(),
      command: _commandOf(json),
      added: (json['added'] as num?)?.toInt(),
      removed: (json['removed'] as num?)?.toInt(),
      diff: _diffOf(json),
      files: GeneratedFile.listFrom(json['files']),
      tests: _testsOf(json),
      changes: _changesOf(json),
      part: AgentPart.tryParse(json['part']),
    );
  }
}

/// A test run's figures, as the server read them from the runner's own summary line.
class StepTests {
  const StepTests({required this.passed, required this.failed});

  static StepTests? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final passed = raw['passed'];
    final failed = raw['failed'];
    if (passed is! num) return null;
    return StepTests(passed: passed.toInt(), failed: failed is num ? failed.toInt() : 0);
  }

  final int passed;
  final int failed;

  Map<String, dynamic> toJson() => {'passed': passed, 'failed': failed};
}

/// One file of a step that changed several.
class StepFileChange {
  const StepFileChange({required this.path, this.added = 0, this.removed = 0, this.diff});

  static StepFileChange? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final path = raw['path']?.toString().trim() ?? '';
    if (path.isEmpty) return null;
    final diff = raw['diff']?.toString();
    return StepFileChange(
      path: path,
      added: (raw['added'] as num?)?.toInt() ?? 0,
      removed: (raw['removed'] as num?)?.toInt() ?? 0,
      diff: diff == null || diff.trim().isEmpty
          ? null
          : (diff.length > kStepDiffMaxChars ? diff.substring(0, kStepDiffMaxChars) : diff),
    );
  }

  final String path;
  final int added;
  final int removed;
  final String? diff;

  Map<String, dynamic> toJson() => {'path': path, 'added': added, 'removed': removed, 'diff': ?diff};
}

/// How much of a step's diff is kept with the turn: enough to read a change, not a whole file.
const kStepDiffMaxChars = 20000;

/// One entry from the backend's whole-turn `plan_summary` -- the plan as composed, not the live
/// per-step progress `TurnStep` already covers. Distinct from `TurnStep`: this reflects the plan
/// at the moment execution finished (final `status` per step), not a chronological event stream.
class PlanStep {
  final String? id;
  final String? kind;
  final String? status;
  final String? description;

  const PlanStep({this.id, this.kind, this.status, this.description});

  Map<String, dynamic> toJson() => {
        'id': id,
        'kind': kind,
        'status': status,
        'description': description,
      };

  factory PlanStep.fromJson(Map<String, dynamic> json) {
    return PlanStep(
      id: json['id']?.toString(),
      kind: json['kind']?.toString(),
      status: json['status']?.toString(),
      description: json['description']?.toString(),
    );
  }
}

/// One advisory risk flag the backend attaches to a held call (`confirmation_summary.py`).
/// [level] is `high`, `medium` or `low`; [code] names the kind (`command`, `sensitive_file`,
/// `migration`, `pipeline`, `deployment`, `remote_write`, `large_change`); [text] is the backend's
/// own English sentence. Advisory only: a call without flags is not thereby safe.
class RiskFlag {
  final String code;
  final String level;
  final String text;

  const RiskFlag({required this.code, required this.level, required this.text});

  Map<String, dynamic> toJson() => {'code': code, 'level': level, 'text': text};

  factory RiskFlag.fromJson(Map<String, dynamic> json) => RiskFlag(
        code: json['code']?.toString() ?? '',
        level: json['level']?.toString() ?? 'low',
        text: json['text']?.toString() ?? '',
      );
}

/// What an approval card offers to save for a held call (ADR-085 `rule_suggestion`): the kind or tool
/// a rule names (`command`, `edit`, `clone`, `push`, or a tool name), the narrowest pattern the
/// server suggests (`npm test *`; null for the whole tool) and how the rule reads (`Command(npm test *)`).
class RuleSuggestion {
  const RuleSuggestion({required this.tool, this.pattern, required this.label});

  final String tool;
  final String? pattern;
  final String label;

  Map<String, dynamic> toJson() => {'tool': tool, 'pattern': pattern, 'label': label};

  /// Null when [json] is not a suggestion this client can show (no tool).
  static RuleSuggestion? tryParse(Object? json) {
    if (json is! Map) return null;
    final tool = json['tool']?.toString() ?? '';
    if (tool.isEmpty) return null;
    final pattern = json['pattern']?.toString();
    final label = json['label']?.toString();
    return RuleSuggestion(
      tool: tool,
      pattern: pattern == null || pattern.trim().isEmpty ? null : pattern,
      label: label == null || label.isEmpty ? (pattern == null ? tool : '$tool($pattern)') : label,
    );
  }
}

/// The always-asks keys the server sends as `permission_lock` (ADR-085). A key this client does not
/// know still locks the call; it is only described in general words.
const kPermissionLockKeys = [
  'private_content',
  'money',
  'delete',
  'outside',
  'deploy',
  'remote_device',
  'secret',
  'operator_rule',
];

/// One tool call the backend is holding pending the user's explicit confirmation
/// (`TurnResult.pending_tool_calls` / the `done` SSE frame's `pending_tool_calls`) -- carries the
/// call's actual arguments, not just its tool name, so the client can show what it's approving.
class PendingToolCall {
  final String? callId;
  final String tool;
  final Map<String, dynamic> arguments;
  // Which turn produced this pending call -- lets the confirmation UI scope itself to the
  // specific assistant message it belongs to instead of a single global list with no owner.
  // Populated client-side from the turn that received it (the backend's `pending_tool_calls`
  // entries don't carry their own turn id -- they're already inside that turn's `done` frame).
  final String? turnId;
  // A real unified diff for this call, when the backend could produce one (currently only for
  // `github_commit_files`/`git_commit` confirmations with an active sandbox session -- see
  // `AIKernel._record_engineer_runs`'s sibling diff-attachment logic). Null means "no diff
  // available", not "no changes" -- callers should fall back to a content-only preview.
  final String? diffPreview;
  // The server-issued, opaque id that approves exactly this call (F-04): the backend stores the
  // held turn and runs only a call identical to this one, once, when this id comes back in
  // `approval_ids`. A call without one (an older backend) cannot be confirmed from here.
  final String? approvalId;
  // A one-line plain description of the call ("Run: npm test") and its advisory risk flags, made by
  // the backend so a phone-sized card can lead with what is being approved instead of the raw command
  // or diff. Both are absent from an older backend: the card then shows the raw detail as before.
  final String? headline;
  final List<RiskFlag> riskFlags;
  // ADR-085: why this call is on the always-asks list (`money`, `outside`, ...). A locked call is
  // offered only "Allow once" and "Deny", and nothing about it is remembered. Null otherwise.
  final String? permissionLock;
  // ADR-085: the rule "Allow for this chat" / "Always allow" would save for this call. Null from an
  // older server, for a locked call, and where no rule fits.
  final RuleSuggestion? ruleSuggestion;
  // A step of a plan held for review before anything ran (`plan_mode` review, or the "Approve the
  // plan" permission mode): the card shows the plan and approves it as a whole.
  final bool review;

  const PendingToolCall({
    this.callId,
    required this.tool,
    this.arguments = const {},
    this.turnId,
    this.diffPreview,
    this.approvalId,
    this.headline,
    this.riskFlags = const [],
    this.permissionLock,
    this.ruleSuggestion,
    this.review = false,
  });

  bool get locked => permissionLock != null;

  bool get canConfirm => approvalId != null && approvalId!.isNotEmpty;

  PendingToolCall copyWith({String? turnId}) => PendingToolCall(
        callId: callId,
        tool: tool,
        arguments: arguments,
        turnId: turnId ?? this.turnId,
        diffPreview: diffPreview,
        approvalId: approvalId,
        headline: headline,
        riskFlags: riskFlags,
        permissionLock: permissionLock,
        ruleSuggestion: ruleSuggestion,
        review: review,
      );

  Map<String, dynamic> toJson() => {
        'call_id': callId,
        'tool': tool,
        'arguments': arguments,
        'turn_id': turnId,
        'diff_preview': diffPreview,
        'approval_id': approvalId,
        'headline': headline,
        'risk_flags': riskFlags.map((f) => f.toJson()).toList(),
        if (permissionLock != null) 'permission_lock': permissionLock,
        if (ruleSuggestion != null) 'rule_suggestion': ruleSuggestion!.toJson(),
        if (review) 'review': true,
      };

  factory PendingToolCall.fromJson(Map<String, dynamic> json) {
    return PendingToolCall(
      callId: json['call_id']?.toString(),
      tool: json['tool']?.toString() ?? '',
      arguments: json['arguments'] is Map
          ? Map<String, dynamic>.from(json['arguments'] as Map)
          : const {},
      turnId: json['turn_id']?.toString(),
      diffPreview: json['diff_preview']?.toString(),
      approvalId: json['approval_id']?.toString(),
      headline: json['headline']?.toString(),
      riskFlags: json['risk_flags'] is List
          ? (json['risk_flags'] as List)
              .whereType<Map>()
              .map((f) => RiskFlag.fromJson(Map<String, dynamic>.from(f)))
              .toList()
          : const [],
      permissionLock: (json['permission_lock']?.toString() ?? '').isEmpty ? null : json['permission_lock'].toString(),
      // A locked call never offers to remember, whatever else the entry says.
      ruleSuggestion: (json['permission_lock']?.toString() ?? '').isEmpty
          ? RuleSuggestion.tryParse(json['rule_suggestion'])
          : null,
      review: json['review'] == true,
    );
  }
}

/// Records a streamed step: a frame for a step already shown replaces it where it stands.
///
/// The server sends one frame when a step starts (`running`) and another when it ends
/// (`succeeded`, `done`, `failed`, `degraded`, ...) under the same `step_id`. Appending both left
/// every finished step's "running" row spinning forever beside its result. The new frame keeps
/// what the earlier one said and it does not (the command, the file). A step without an id cannot
/// be matched and is appended, as before.
void upsertStep(List<TurnStep> steps, TurnStep step) {
  final id = step.stepId;
  if (id != null) {
    final index = steps.indexWhere((s) => s.stepId == id);
    if (index >= 0) {
      steps[index] = step.mergedOver(steps[index]);
      return;
    }
  }
  steps.add(step);
}


/// A short, bounded note for one of the agent loop's own frames ([kLoopFrameTypes] in
/// `sse_agent_client.dart`), or null when the frame needs none (`budget` arrives every pass).
/// Carries slugs and counts only, never message text, so it is safe to store with the turn.
String? loopFrameNote(String? type, Map<String, dynamic>? data) {
  String slug(Object? raw) {
    final cleaned = (raw?.toString() ?? '').toLowerCase().replaceAll(RegExp(r'[^a-z0-9_]'), '');
    return cleaned.isEmpty ? 'unknown' : (cleaned.length > 40 ? cleaned.substring(0, 40) : cleaned);
  }

  switch (type) {
    case 'stuck':
      return 'stuck:${slug(data?['rule'])}';
    case 'critic':
      final findings = data?['findings'];
      return 'critic:${slug(data?['stage'])}:${findings is List ? findings.length : 0}';
    case 'context_pressure':
      final percent = data?['percent'];
      return 'context_pressure:${percent is num ? percent.round() : 0}';
    case 'pause_timeout':
      return 'pause_timeout';
    case 'redirected':
      return 'redirected';
    // Said by the message itself, which goes back to waiting for the turn to end.
    case 'redirect_failed':
      return null;
    default:
      return null;
  }
}
