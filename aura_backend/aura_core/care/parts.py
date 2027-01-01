"""The map of AURA: 16 modules and 92 parts, and the files each part is made of (ADR-093).

Made by hand from the code, because no list in the repository covers every part. A file belongs to the part whose
pattern names it most closely (the longest pattern that matches), so a broad pattern can sit under a narrow one.
A file no pattern names is shown as "not placed yet" in the console; nothing is hidden.

Each line of :data:`_MAP` is ``key | English | Arabic | patterns``. In a pattern ``*`` also matches ``/``.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable, Mapping

__all__ = ["MODULES", "Module", "Part", "is_product_file", "part_of_file", "part_of_route", "snapshot"]

_SHORT = {
    "C/": "aura_backend/aura_core/", "B/": "aura_backend/", "F/": "aura_client/lib/features/",
    "K/": "aura_client/lib/core/", "D/": "aura_client/lib/desktop/", "P/": "aura_admin/app/(console)/",
    "S/": "aura_admin/src/",
}

_MAP = """
# chat | Chat and answers | الشات والردود
chat.chat | Chat | الشات | C/api/v3.py C/domain/messages.py C/domain/context.py C/context/* C/nlp/* C/text/* C/prompts/* F/chat/* K/ai/* B/api/chats.py C/adapters/postgres_store.py C/adapters/memory_stores.py B/services/sse_marker_splitter.py B/services/sentiment.py C/*turn_runs.py C/adapters/cache_turn_run_log.py C/domain/text.py C/domain/instruction.py C/domain/caller_context.py C/ports/prompts.py C/adapters/*prompt_pins.py B/services/user_*.py C/api/models.py
chat.sources | Answer sources | مصادر الرد | C/domain/answer_sources.py F/chat/*answer_sources* F/chat/*citation* K/ai/chat_sources_choice.dart
chat.format | Formulas and code blocks | المعادلات وأجزاء الكود | C/text/maths.py C/text/markdown_blocks.py K/markdown/* F/chat/*code_preview* F/chat/*answer_table*
chat.files | Files in a chat | الملفات جوه الشات | C/*chat_files* K/ai/chat_files/* F/chat/*chat_files* F/chat/*chat_document_upload* C/api/uploads.py
chat.share | Sharing a chat | مشاركة الشات | C/sharing/* C/*sharing.py C/api/shared_conversations.py F/workspaces/*shared_chats*
chat.ratings | Ratings | تقييم الردود | C/learning/feedback.py C/adapters/postgres_feedback.py F/chat/*feedback*
chat.search | Search in chats | البحث في الشاتات | F/search/* F/chat/*chats_list* F/command_palette/*
# models | AI models and cost | الموديلات والتكلفة
models.providers | Providers | مزودين الموديلات | C/llm/* C/domain/llm.py C/ports/llm.py C/domain/cloudflare_provider.py C/domain/network.py C/adapters/cloudflare_account.py B/services/ai.py B/services/ollama.py C/adapters/gpu_probe.py
models.routing | Choosing a model | اختيار الموديل | C/llm/router.py C/llm/complexity.py C/llm/workload.py C/llm/sensitivity.py C/ml/* B/routing_centroids.json B/sentiment_centroids.json C/domain/reasoning.py
models.backups | Backups when one fails | البدائل لما موديل يقع | C/llm/backups.py C/llm/circuit.py C/llm/deadline.py C/llm/admission.py
models.cache | Saved answers | الردود المحفوظة | C/llm/cache.py C/cag/* C/domain/cag.py C/history/cache_log.py C/adapters/redis_cache.py
models.limits | Daily limits | الحدود اليومية | C/llm/quota.py C/llm/spend.py C/domain/tokens.py C/history/usage.py C/api/usage*.py B/services/budget.py
models.menu | Chat model menu | قايمة الموديلات | C/llm/choices.py C/*model_choices* C/*model_settings* K/ai/chat_model_choice.dart F/chat/*chat_model_*
# agents | Planning and agents | التخطيط والوكلاء
agents.planner | Planner | المخطط | C/planning/* C/domain/planning.py C/execution/* C/reasoning/* C/kernel/* C/domain/engineering.py C/domain/engineer_output.py C/domain/step_values.py K/ai/orchestrator/* C/domain/gate.py C/domain/delivery.py C/domain/project.py C/domain/output_schema.py C/domain/ausm.py
agents.agents | Agents | الوكلاء | C/agents/* C/api/agents.py C/api/agent_audit.py C/api/agent_runs.py C/*agent_runs.py B/services/agent*.py F/chat/*active_agent* F/engineering/*agents_card*
agents.parallel | Helpers in parallel | مساعدين مع بعض | C/kernel/divided_turns.py C/kernel/parts.py C/kernel/team.py C/domain/parts.py C/tools/part_reading.py C/tools/delegation.py F/chat/*agent_part*
agents.custom | Your own agents | وكلاءك انت | C/*custom_agents.py C/agents/custom.py
agents.skills | Skills | المهارات | C/skills/* C/*skills.py C/adapters/github_skill_source.py F/skills/* F/chat/*skill* K/ai/skills_client.dart K/ai/chat_skill_choice.dart
agents.scheduled | Scheduled runs | التشغيل المجدول | C/*agent_schedules* C/tasks/* C/api/agent_tasks.py C/triggers/* F/engineering/*agent_task*
# tools | Tools and approvals | الأدوات والموافقات
tools.list | Tool list | قايمة الأدوات | C/tools/* C/domain/tools.py C/domain/web_intent.py C/domain/side_effects.py P/ai/tools/* S/components/tools/* F/chat/*tool_* F/settings/*tools_page*
tools.permissions | Permissions | الصلاحيات | C/*permission* C/*preapprovals.py C/tools/policy*.py C/tools/confinement.py F/permissions/* K/ai/chat_permission_mode.dart
tools.approvals | Approvals | الموافقات | C/*approvals.py C/*approval_holds.py C/execution/confirmations.py C/tools/confirmation_summary.py F/approvals/* F/chat/*approval* F/chat/*pending_action*
tools.autonomy | How much it does alone | بيعمل إيه لوحده | C/tools/autonomy.py C/execution/stuck.py C/execution/cancellation.py C/domain/cooperative_stop.py
tools.connected | Connected services | الخدمات المربوطة | C/adapters/mcp_client.py C/adapters/credential_vault.py B/services/drive.py B/services/google_oauth.py B/services/automation.py B/api/automation.py
# code | Code | الكود
code.computer | Computer sessions | جلسات الكمبيوتر | C/*remote_control.py C/domain/remote.py C/ports/remote.py C/*host_* C/kernel/folder_turns.py C/domain/folder.py D/remote/* F/engineering/*remote* F/engineering/*host_* F/chat/*folder* K/ai/chat_remote_relay.dart K/ai/engineer/* C/adapters/redis_relay_bus.py
code.cloud | Cloud sessions | جلسات السحابة | C/*cloud_* F/engineering/*cloud*
code.sandbox | Sandboxes | البيئات المعزولة | C/*sandbox* C/tools/open_exec.py C/tools/background_commands.py C/domain/cloud_sandbox.py deploy/sandbox/* deploy/sandbox-broker/* F/chat/*sandbox*
code.github | GitHub | جيت هاب | C/*github* C/domain/repository_*.py C/tools/repository_look.py C/kernel/repository_turns.py B/api/v2/github_integration.py B/services/github_oauth_state.py B/infrastructure/db/github_identity_repo.py F/engineering/*github* F/chat/*repo_picker* K/ai/chat_repo_choice.dart F/engineering/*git_init*
code.files | Files and changes | الملفات والتغييرات | C/*saved_changes.py C/*workspace_changes.py C/domain/workbench.py C/domain/workspace_text.py C/domain/files.py C/tools/workspace*.py C/tools/coding.py C/tools/open_workspace.py C/execution/authoring.py C/ports/coding.py C/*engineering_*.py C/*engineer_*.py F/engineering/* F/chat/*files_changed* F/chat/*diff_view* C/adapters/coding_fakes.py
code.commits | Commits | حفظ التغييرات | C/*folder_commit.py C/llm/commit_message.py F/chat/*folder_commit* K/ai/commit_consent.dart
code.pairing | Pairing a computer | ربط الكمبيوتر | B/services/device_pairing.py B/services/device_kill.py B/services/desktop_handoff.py F/engineering/*computer* F/engineering/*pairing*
# knowledge | Knowledge and search | المعرفة والبحث
knowledge.uploads | Uploads | رفع الملفات | C/knowledge/* C/api/knowledge.py C/domain/knowledge.py C/domain/documents.py C/domain/extraction.py C/ports/documents.py C/ports/extraction.py C/adapters/memory_extractor.py C/adapters/tesseract_ocr.py F/knowledge/* K/ai/knowledge/*
knowledge.sources | Knowledge sources | مصادر المعرفة | C/learning/* C/adapters/postgres_sources.py C/*advisories* C/adapters/osv_feed.py P/knowledge/*
knowledge.passages | Finding passages | إيجاد الفقرات | C/rag/* C/knowledge/retrieval.py C/knowledge/reranking.py C/knowledge/index_manager.py C/adapters/qdrant_*.py C/llm/embeddings.py B/services/rag.py
knowledge.graph | Knowledge graph | خريطة المعرفة | C/domain/graph.py C/adapters/postgres_graph.py C/knowledge/graph_pipeline.py C/tools/graph_tools.py
knowledge.web | Web search | البحث في الويب | C/tools/websearch.py C/tools/web_intent.py C/security/pinned_http.py deploy/searxng/*
knowledge.research | Research Agent | وكيل البحث | C/tools/research.py C/kernel/research_handoff.py C/knowledge/content_policy.py C/tools/open/autonomous_research_and_synthesis_tool.py C/tools/open/research_ext.py
# personal | Memory and personal | الذاكرة والشخصي
personal.memories | Memories | الذكريات | C/memory/* C/api/memory.py C/domain/memory.py F/memory/* F/chat/*memory* B/services/memory.py K/ai/memory/*
personal.tasks | Tasks | المهام | C/tools/personal_os.py F/tasks/*
personal.reminders | Reminders | التذكيرات | C/domain/reminders.py C/notifications/task_reminders.py C/adapters/postgres_task_reminders.py
personal.records | Personal records | السجلات الشخصية | C/domain/personal_os.py C/adapters/postgres_*personal_os.py C/adapters/postgres_goals.py C/domain/goals.py B/api/v2/sync.py B/services/sync_retention.py K/sync/* K/database/* F/sync/*
personal.briefing | Daily briefing | الملخص اليومي | B/services/daily_briefing.py B/services/insights.py B/api/v2/insights.py C/adapters/postgres_insights.py C/triggers/briefing.py
# media | Voice, pictures and files | الصوت والصور والملفات
media.voice | Voice | الصوت | C/voice/* C/api/voice_live.py C/ports/speech.py C/adapters/*tts.py C/adapters/*stt.py C/adapters/*speech*.py C/adapters/silero_vad.py C/adapters/spoken_text.py F/voice_live/* F/chat/*voice* K/ai/voice/*
media.vision | Understanding pictures | فهم الصور | C/vision/* C/domain/images.py C/ports/images.py C/adapters/pillow_images.py F/chat/*chat_image* F/chat/*phone_photos* K/ai/vision/*
media.documents | Made documents | المستندات اللي بيعملها | C/*document_rendering.py C/*generated_documents.py C/api/generated_files.py C/adapters/pdf_renderer.py C/adapters/queued_renderer.py C/adapters/fonts/* C/domain/templates.py C/plans/generated_allowance.py F/generated_files/*
media.media | Made pictures and video | الصور والفيديو اللي بيعملها | C/*media*.py C/adapters/cloudflare_images.py F/generated_files/*video* F/generated_files/*image* P/ai/generated-media/*
# learning | Learning | التعلم
learning.lessons | Lessons | الدروس | C/learning/lessons.py C/learning/model_lessons.py C/domain/lessons.py B/api/learning.py B/services/learning_pipeline.py P/ai/learning/*
learning.exams | Exams | الاختبارات | C/evaluation/* B/evaluation/* C/learning/approval.py C/mlops/* C/ports/mlops.py C/adapters/postgres_experiments.py C/adapters/postgres_models.py
learning.check | Model check | مراقبة الموديلات | C/learning/model_monitor.py S/components/model-monitor-card.tsx S/components/scorecard-card.tsx P/(health)/health/model-monitor/*
learning.own | Own Arabic model | موديل عربي خاص | deploy/finetune/* C/learning/finetune.py C/learning/datasets.py C/learning/domain_dataset.py C/adapters/local_lora_trainer.py C/adapters/ml/* deploy/spaces/* deploy/chat-backup-model/*
# factory | Connected systems | الأنظمة المتوصّلة
factory.companies | Companies | الشركات | C/*companies.py C/api/admin_teams.py P/companies/* S/components/companies/* S/components/company-*.tsx S/lib/teams.ts
factory.sources | Data sources | مصادر البيانات | C/adaptation/* C/adapters/connectors/* C/*connectors.py C/domain/adaptation_ops.py P/adaptation/* S/lib/adaptation.ts deploy/velvet-link/*
factory.blueprints | Blueprints | المخططات | C/adaptation/compiler.py C/adaptation/planner.py C/adaptation/factories/* C/adaptation/capabilities/* C/domain/blueprint.py C/domain/compilation.py C/domain/capabilities.py P/adaptation/blueprints/* C/*adaptation.py
factory.drift | Drift watch | متابعة التغير | C/adaptation/drift.py C/adaptation/discovery.py C/domain/discovery.py C/domain/twin.py C/adaptation/twin.py P/adaptation/drift/*
factory.members | Members | الأعضاء | C/adaptation/access.py P/companies/lists/*
# accounts | Accounts, plans and payments | الحسابات والباقات والدفع
accounts.signin | Sign-in | تسجيل الدخول | B/api/v2/auth.py B/services/jwt_auth.py B/services/rbac.py B/services/attestation/* C/security/authenticator.py C/adapters/platform_verify.py C/adapters/identity_reverify.py C/api/ws_auth.py K/auth/* F/auth/* B/infrastructure/db/user_repo.py C/adapters/postgres_app_users.py B/services/deterministic_id.py C/*email.py
accounts.teams | Teams | الفرق | C/tenancy/* C/*tenancy.py C/api/workspaces.py C/adapters/postgres_workspaces.py F/workspaces/* K/workspaces/*
accounts.limits | Plans and limits | الباقات والحدود | C/plans/* C/*plans.py C/*tool_usage.py C/*cloud_limits.py F/workspaces/*plan* F/workspaces/*over_limit* F/chat/*limit_card* F/chat/*plan_notice* P/people/plan-limits/*
accounts.payments | Payments | المدفوعات | C/billing/* C/*billing.py C/*pricing.py C/adapters/paymob.py C/adapters/fawry.py C/adapters/apple_store.py C/adapters/google_play.py F/workspaces/*store_* P/people/payments/* P/people/pricing/* S/lib/payments.ts S/components/record-payment-panel.tsx S/components/discount-action.tsx
accounts.export | Export and delete | التصدير والحذف | C/*account_export*.py C/api/export.py B/api/account.py B/api/me.py K/account/* F/account/*
accounts.held | People held | الحسابات الموقوفة | P/people/held/* S/lib/access-expiry.ts S/components/people/access-panel.tsx
# safety | Safety and security | الأمان
safety.guards | Guards | الحراسة | C/safety/* C/domain/safety.py C/domain/untrusted.py C/domain/identity.py C/api/request_hygiene.py C/security/* B/services/security.py C/api/security_headers.py C/config/external_inference.py K/security/*
safety.encryption | Encryption | التشفير | C/*crypto.py C/*user_data_keys.py C/domain/user_keys.py K/security/encryption*.dart K/security/data_key*.dart
safety.keys | Keys | المفاتيح | C/*service_keys.py C/security/secret_manager.py C/adapters/control_store.py C/control/keys.py C/domain/secret_catalog.py B/infrastructure/secret_hydration.py P/platform/keys/* S/components/platform/service-keys-panel.tsx
safety.dependencies | Dependency warnings | تحذيرات المكتبات | C/*advisories*.py C/learning/osv_sync.py C/adapters/osv_feed.py B/requirements* aura_admin/package*.json aura_client/pubspec.* aura_hostd/pubspec.*
# app | Phone and web app | تطبيق الموبايل والويب
app.home | Home and menu | الرئيسية والقايمة | K/routing/* K/design_system/* K/theme/* K/locale/* K/platform/* K/network/* K/errors/* K/undo/* K/shortcuts/* K/config/* aura_client/lib/main.dart aura_client/lib/l10n/* aura_client/assets/* aura_client/web/* aura_client/android/* aura_client/ios/*
app.settings | Settings | الإعدادات | F/settings/*
app.library | Library | المكتبة | F/library/* F/generated_files/*my_files*
app.inbox | Inbox and alerts | الإشعارات | C/notifications/* C/*notifications.py C/push/* C/*push*.py F/inbox/* F/notifications/* K/notifications/* F/engineering/*notification*
app.onboarding | First steps | الخطوات الأولى | F/onboarding/*
app.updates | Updates | التحديثات | C/client_updates/* C/*client_updates.py K/update/* P/platform/app-versions/*
# windows | Windows app | تطبيق ويندوز
windows.editor | Editor | المحرر | D/* aura_client/lib/desktop.dart aura_client/windows/* aura_client/linux/* aura_client/macos/*
windows.files | File list | قايمة الملفات | D/explorer/* D/workspace/* D/search/* D/editor/quick_open_dialog.dart
windows.terminal | Terminal | الطرفية | D/terminal/* D/output/* K/hostd/hostd_terminal* K/hostd/hostd_debug* D/debug/* aura_hostd/lib/src/*pty* aura_hostd/lib/src/*terminal*
windows.git | Git | جيت | D/git/* D/state/git_notifier.dart aura_hostd/lib/src/git_*.dart aura_hostd/lib/src/folder_commit.dart aura_hostd/lib/src/diff_util.dart
windows.host | Host program | البرنامج المساعد | aura_hostd/* K/hostd/* D/host/*
windows.updates | Updates | التحديثات | D/update/* aura_hostd/lib/src/self_update.dart
windows.settings | Settings | الإعدادات | D/settings/*
# console | Console | لوحة التحكم
console.health | Health | الصحة | P/(health)/* S/components/grafana-frame.tsx S/lib/grafana.ts S/components/platform/monitoring-panel.tsx C/api/admin_engineer.py
console.ai | AI stack | الموديلات | P/ai/* S/components/cloudflare* C/control/cloudflare.py C/control/space.py C/adapters/cloudflare_*.py C/adapters/hf_space.py
console.knowledge | Knowledge | المعرفة | C/control/vector.py P/platform/vector/* S/components/adaptation-job.tsx P/knowledge/page.tsx
console.factory | Factory | المصنع | P/adaptation/layout.tsx P/adaptation/page.tsx C/api/admin_adaptation.py C/api/admin_companies.py
console.people | People | الناس | P/people/* S/components/people/* S/components/invite-to-sign-in.tsx C/api/admin_plans.py C/api/admin_pricing.py
console.approvals | Approvals | الموافقات | P/approvals/*
console.history | History | السجل | P/history/* C/history/run_search.py C/adapters/postgres_audit.py
console.platform | Platform | المنصة | aura_admin/* C/control/* C/api/admin*.py C/domain/control.py C/ports/control_plane.py C/adapters/settings_probe.py C/adapters/railway_platform.py C/*care*.py B/api/admin_platform.py
# platform | Website and platform | الموقع والمنصة
platform.website | Website | الموقع | aura_web/* firebase.json
platform.releases | Releases | الإصدارات | .github/* deploy_*.ps1 deploy_*.sh B/Dockerfile B/docker-entrypoint.sh B/.dockerignore aura_admin/Dockerfile* deploy/railway/* deploy/ci/* deploy/scripts/* deploy/docker-compose* docker-compose.yml deploy/nginx/* package*.json deploy/.* B/aura_service.py B/config.py C/config/* C/container.py C/domain/errors.py C/domain/failure_kinds.py C/domain/identifiers.py C/domain/serialization.py C/api/contract.py C/*runtime.py B/api/http_errors.py aura_client/config/* run_*
platform.jobs | Background jobs | الشغل في الخلفية | B/tasks.py B/celery_app.py B/beat_guard.py C/observability/background_jobs.py C/api/engineering_jobs.py C/*outbox.py C/domain/events.py C/domain/reconcile.py C/adapters/postgres_jobs.py B/scripts/*
platform.database | Database | قاعدة البيانات | B/alembic* B/infrastructure/* B/legacy_postgres.py B/services/schema_readiness.py C/domain/idempotency.py C/*idempotency.py C/ports/storage.py deploy/postgres/* B/backfill_firestore.py
platform.backups | Backups | النسخ الاحتياطي | deploy/backup/* deploy/scripts/*backup* deploy/scripts/*restore* B/scripts/key_escrow_drill.py
platform.monitoring | Monitoring | المراقبة | C/observability/* C/adapters/grafana_cloud.py C/control/monitoring.py C/control/assets/* C/api/scrape_health.py C/api/cloud_scrape.py C/api/http_metrics.py C/adapters/postgres_telemetry.py C/domain/telemetry.py deploy/monitoring/* B/uvicorn-logging.json C/care/* C/adapters/alert_rules.py
"""

#: The start of an address, with what it belongs to. The longest match wins.
_ROUTES = {
    "/api/v3/chat": "chat.chat", "/api/v3/chats": "chat.chat", "/api/v3/sessions": "chat.chat",
    "/api/v3/shared": "chat.share", "/api/v3/feedback": "chat.ratings", "/api/v3/files": "media.documents",
    "/api/v3/models": "models.menu", "/api/v3/usage": "models.limits", "/api/v3/me/usage": "models.limits",
    "/api/v3/me/model-settings": "models.menu", "/api/v3/agents": "agents.agents",
    "/api/v3/agents/tasks": "agents.scheduled", "/api/v3/skills": "agents.skills", "/api/v3/tools": "tools.list",
    "/api/v3/approvals": "tools.approvals", "/api/v3/permissions": "tools.permissions",
    "/api/v3/remote": "code.computer", "/api/v3/host": "code.computer", "/api/v3/desktop": "code.pairing",
    "/api/v3/cloud": "code.cloud", "/api/v3/engineering": "code.files", "/api/v3/integrations/github": "code.github",
    "/api/v2/github": "code.github", "/api/v3/knowledge": "knowledge.uploads",
    "/api/v3/knowledge/graph": "knowledge.graph", "/api/v3/memory": "personal.memories",
    "/api/v2/sync": "personal.records", "/api/v2/insights": "personal.briefing", "/api/v3/voice": "media.voice",
    "/api/v3/auth": "accounts.signin", "/api/v2/auth": "accounts.signin", "/api/v3/workspaces": "accounts.teams",
    "/api/v3/plans": "accounts.limits", "/api/v3/billing": "accounts.payments", "/api/v3/account": "accounts.export",
    "/api/v3/me": "accounts.export", "/api/v3/notifications": "app.inbox", "/api/v3/push": "app.inbox",
    "/api/v3/client": "app.updates", "/api/v3/admin": "console.platform",
}

#: What the product is made of. Tests, documents and generated pages are not parts of AURA.
_PRODUCT = re.compile(r"^(?:aura_(?:backend|client|admin|hostd|web)|deploy|\.github)/|^[^/]+\.(?:ps1|sh|json|yml)$")
_ASIDE = re.compile(
    r"(?:^|/)(?:tests?|integration_test|fixtures|docs?|e2e|node_modules)/|(?:^|/)test_[^/]*$|_test\.dart$|\.(?:md|lock)$|"
    r"(?:^|/)(?:\.gitignore|\.gitkeep|\.metadata|__init__\.py|pytest\.ini|analysis_options\.yaml|l10n\.yaml)$|^\.github/actionlint")


@dataclass(frozen=True, slots=True)
class Part:
    key: str
    name: str
    name_ar: str
    patterns: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Module:
    key: str
    name: str
    name_ar: str
    parts: tuple[Part, ...]


def _expand(pattern: str) -> str:
    for short, full in _SHORT.items():
        if pattern.startswith(short):
            return full + pattern[len(short):]
    return pattern


def _load() -> tuple[Module, ...]:
    modules: list[Module] = []
    for line in _MAP.strip().splitlines():
        cells = [c.strip() for c in line.lstrip("# ").split("|")]
        if line.startswith("#"):
            modules.append(Module(cells[0], cells[1], cells[2], ()))
            continue
        last = modules[-1]
        part = Part(cells[0], cells[1], cells[2], tuple(_expand(p) for p in cells[3].split()))
        modules[-1] = Module(last.key, last.name, last.name_ar, last.parts + (part,))
    return tuple(modules)


MODULES = _load()


@lru_cache(maxsize=1)
def _rules() -> tuple[tuple[int, re.Pattern[str], str], ...]:
    rules = [
        (len(p.replace("*", "")), re.compile(re.escape(p).replace(r"\*", ".*") + r"\Z"), part.key)
        for module in MODULES for part in module.parts for p in part.patterns
    ]
    return tuple(sorted(rules, key=lambda r: -r[0]))


def is_product_file(path: str) -> bool:
    return bool(_PRODUCT.search(path)) and not _ASIDE.search(path)


def part_of_file(path: str) -> str | None:
    return next((key for _, pattern, key in _rules() if pattern.match(path)), None)


def part_of_route(path: str) -> str | None:
    """``path`` is already cleaned (``cleaner.clean_path``)."""
    found = [p for p in _ROUTES if path == p or path.startswith(p + "/")]
    return _ROUTES[max(found, key=len)] if found else None


def snapshot(files: Mapping[str, str] | Iterable[tuple[str, str]]) -> dict[str, object]:
    """``files`` is path to content hash, as Git has them. For each part: how many files, and one fingerprint that
    changes when any of them does."""
    grouped: dict[str, list[str]] = {part.key: [] for module in MODULES for part in module.parts}
    unplaced: list[str] = []
    for path, sha in sorted(dict(files).items()):
        if not is_product_file(path):
            continue
        key = part_of_file(path)
        if key is None:
            unplaced.append(path)
        else:
            grouped[key].append(f"{path}:{sha}")
    return {
        "parts": {
            key: {"files": len(rows), "fingerprint": hashlib.sha256("\n".join(rows).encode()).hexdigest()[:16]}
            for key, rows in grouped.items()
        },
        "unplaced": unplaced[:200],
        "unplaced_count": len(unplaced),
    }
