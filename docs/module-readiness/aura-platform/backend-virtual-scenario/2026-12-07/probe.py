"""Virtual-scenario backend probe, one flow per test area (T01..T16). Run from aura_backend/."""
import json, sys, time, uuid, datetime as dt
import httpx
from services.jwt_auth import create_access_token

B = "http://127.0.0.1:8765"
def tok(uid, email, role=None):
    return create_access_token({"uid": uid, "email": email, "name": uid, "email_verified": True, "role": role})
UA = str(uuid.uuid4()); UB = str(uuid.uuid4()); UADM = str(uuid.uuid4()); UDEV = str(uuid.uuid4())
H = {
    "a": {"Authorization": f"Bearer {tok(UA, 'a@test.local')}", "X-Device-Attestation": "aura_dev_attestation"},
    "b": {"Authorization": f"Bearer {tok(UB, 'b@test.local')}", "X-Device-Attestation": "aura_dev_attestation"},
    "adm": {"Authorization": f"Bearer {tok(UADM, 'admin@test.local', 'SuperAdmin')}", "X-Device-Attestation": "aura_dev_attestation"},
    "dev": {"Authorization": f"Bearer {tok(UDEV, 'dev@test.local', 'Developer')}", "X-Device-Attestation": "aura_dev_attestation"},
    "anon": {},
}
c = httpx.Client(base_url=B, timeout=60)
R = []
def rec(area, name, r, ok, note=""):
    code = r.status_code if hasattr(r, "status_code") else r
    body = ""
    if hasattr(r, "text") and not ok:
        body = r.text[:220].replace("\n", " ")
    R.append({"area": area, "name": name, "code": code, "ok": bool(ok), "note": note or body})
def call(area, name, method, path, who="a", expect=(200, 201, 204), check=None, **kw):
    try:
        r = c.request(method, path, headers=H[who], **kw)
    except Exception as e:
        R.append({"area": area, "name": name, "code": "EXC", "ok": False, "note": repr(e)[:200]}); return None
    ok = r.status_code in expect
    note = ""
    if ok and check:
        try:
            res = check(r)
            if res is not True:
                ok, note = False, str(res)
        except Exception as e:
            ok, note = False, f"check failed: {e!r}"[:200]
    rec(area, name, r, ok, note)
    return r
J = lambda r: r.json()
now = dt.datetime.now(dt.timezone.utc)

# ---------- T01 environment / health ----------
call("T01", "health/live", "GET", "/health/live", "anon")
call("T01", "health/ready healthy", "GET", "/health/ready", "anon", check=lambda r: J(r)["healthy"] is True or J(r))
call("T01", "health/version identified", "GET", "/health/version", "anon",
     check=lambda r: J(r).get("identified", True) or f"release unidentified: {J(r)}")
call("T01", "capabilities", "GET", "/api/v3/capabilities")
call("T01", "runtime/status (user: 403 expected)", "GET", "/api/v3/runtime/status", expect=(403,))
call("T01", "runtime/status (developer)", "GET", "/api/v3/runtime/status", "dev")

# ---------- T02 auth / onboarding / account ----------
call("T02", "no token -> 401", "GET", "/api/v3/me", "anon", expect=(401,))
H["bad"]={"Authorization": "Bearer x.y.z"}
call("T02", "garbage token -> 401", "GET", "/api/v3/me", "bad", expect=(401,))
call("T02", "auth/nonce", "POST", "/api/v3/auth/nonce", "anon", json={})
call("T02", "auth/token (no firebase id_token) refused cleanly", "POST", "/api/v3/auth/token", "anon", expect=(400, 401, 422), json={"id_token": "bogus"})
call("T02", "auth/refresh bogus -> 401", "POST", "/api/v3/auth/refresh", "anon", expect=(401, 400), json={"refresh_token": "nope"})
call("T02", "GET /me (profile/onboarding)", "GET", "/api/v3/me")
call("T02", "PATCH /me", "PATCH", "/api/v3/me", json={"display_name": "User A", "language": "ar", "timezone": "Africa/Cairo"},
     check=lambda r: J(r).get("display_name") == "User A" or J(r))
call("T02", "GET /me/export (DSAR)", "GET", "/api/v3/me/export")
call("T02", "desktop pair/start", "POST", "/api/v3/auth/desktop/pair/start", "anon", json={})
call("T02", "desktop devices list", "GET", "/api/v3/auth/desktop/devices")

# ---------- T03 home / notifications ----------
call("T03", "notifications list", "GET", "/api/v3/notifications")
call("T03", "notifications unread-count", "GET", "/api/v3/notifications/unread-count")
call("T03", "notifications read-all", "POST", "/api/v3/notifications/read-all")
call("T03", "push device register", "POST", "/api/v3/push/devices", json={"device_id": "dev-a", "token": "fcm-tok", "platform": "android"})
call("T03", "push device delete", "DELETE", "/api/v3/push/devices/dev-a")
call("T03", "insights list (home cards)", "GET", "/api/v3/insights")
call("T03", "insights generate", "POST", "/api/v3/insights/generate")

# ---------- T04 chat & voice ----------
sid = f"s-{uuid.uuid4().hex[:8]}"
r = call("T04", "POST /chat (echo provider)", "POST", "/api/v3/chat", json={"message": "Hello AURA", "session_id": sid},
         check=lambda r: bool(J(r).get("message")) or f"empty answer: {str(J(r))[:150]}")
turn_id = (J(r) if r is not None and r.status_code == 200 else {}).get("turn_id")
with c.stream("POST", "/api/v3/chat/stream", headers=H["a"], json={"message": "stream please", "session_id": sid}) as s:
    body = "".join(s.iter_text())
    rec("T04", "POST /chat/stream SSE", s.status_code, s.status_code == 200 and "data:" in body, "" if "data:" in body else body[:200])
call("T04", "chat detach run", "POST", "/api/v3/chat", json={"message": "background", "session_id": sid, "detach": True})
call("T04", "chats list", "GET", "/api/v3/chats")
cid = str(uuid.uuid4())
call("T04", "chats create", "POST", "/api/v3/chats", json={"id": cid, "title_enc": "t"})
call("T04", "chats get", "GET", f"/api/v3/chats/{cid}")
call("T04", "chats messages", "GET", f"/api/v3/chats/{cid}/messages")
call("T04", "chats pin", "POST", f"/api/v3/chats/{cid}/pin")
call("T04", "chats archive", "POST", f"/api/v3/chats/{cid}/archive")
call("T04", "user B cannot read A's chat", "GET", f"/api/v3/chats/{cid}", "b", expect=(403, 404))
call("T04", "session checkpoint save", "POST", f"/api/v3/sessions/{sid}/checkpoint", json={})
call("T04", "session checkpoint read", "GET", f"/api/v3/sessions/{sid}/checkpoint")
call("T04", "session export", "GET", f"/api/v3/sessions/{sid}/export")
if turn_id:
    call("T04", "turn usage", "GET", f"/api/v3/turns/{turn_id}/usage")
    call("T11", "feedback on turn", "POST", "/api/v3/feedback", json={"turn_id": turn_id, "rating": 1, "comment": "good"})
else:
    R.append({"area": "T04", "name": "turn_id in chat response", "code": "-", "ok": False, "note": "no turn_id returned"})
call("T04", "voice/speak (TTS)", "POST", "/api/v3/voice/speak", json={"text": "hello"})
call("T04", "voice/transcribe (STT) tiny wav", "POST", "/api/v3/voice/transcribe",
     files={"file": ("a.wav", b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x80>\x00\x00\x00}\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00", "audio/wav")})
try:
    from websockets.sync.client import connect
    with connect(f"ws://127.0.0.1:8765/api/v3/voice/live?token={H['a']['Authorization'][7:]}", open_timeout=5) as ws:
        R.append({"area": "T04", "name": "voice/live WS handshake", "code": 101, "ok": True, "note": ""})
except Exception as e:
    R.append({"area": "T04", "name": "voice/live WS handshake", "code": "WS", "ok": False, "note": repr(e)[:200]})

# ---------- T05 knowledge & memory ----------
r = call("T05", "knowledge ingest", "POST", "/api/v3/knowledge/documents",
         json={"title": "Leave policy", "content": "Annual leave is 21 days per year for all permanent staff."})
doc_id = (J(r) if r is not None and r.status_code in (200, 201) else {}).get("document_id")
call("T05", "knowledge list", "GET", "/api/v3/knowledge/documents")
call("T05", "knowledge search finds doc", "POST", "/api/v3/knowledge/search", json={"query": "annual leave days"},
     check=lambda r: ("21 days" in r.text) or f"not found: {r.text[:150]}")
call("T05", "knowledge search as B isolated", "POST", "/api/v3/knowledge/search", "b", json={"query": "annual leave days"},
     check=lambda r: ("21 days" not in r.text) or "LEAK: B sees A's document")
call("T05", "knowledge upload (file)", "POST", "/api/v3/knowledge/documents/upload",
     data={"title": "Office hours"}, files={"file": ("n.txt", b"Office opens at 9am.", "text/plain")})
call("T05", "knowledge graph", "GET", "/api/v3/knowledge/graph")
call("T05", "knowledge cag", "GET", "/api/v3/knowledge/cag")
if doc_id:
    call("T05", "knowledge get doc", "GET", f"/api/v3/knowledge/documents/{doc_id}")
    call("T05", "B cannot delete A's doc", "DELETE", f"/api/v3/knowledge/documents/{doc_id}", "b", expect=(403, 404))
    call("T05", "knowledge delete doc", "DELETE", f"/api/v3/knowledge/documents/{doc_id}")
r = call("T05", "memory write", "POST", "/api/v3/memory", json={"content": "My favourite colour is teal", "subject": "favourite colour"})
call("T05", "memory list", "GET", "/api/v3/memory", check=lambda r: "teal" in r.text or f"not listed: {r.text[:150]}")
call("T05", "memory isolated from B", "GET", "/api/v3/memory", "b", check=lambda r: "teal" not in r.text or "LEAK")
call("T05", "memory lessons", "GET", "/api/v3/memory/lessons")
call("T05", "chat uses memory/knowledge", "POST", "/api/v3/chat", json={"message": "What is my favourite colour?", "session_id": sid, "use_memory": True})

# ---------- T06/T07 personal OS via sync ----------
def mut(table, payload, op="upsert", _id=None):
    return {"table": table, "op": op, "id": _id or str(uuid.uuid4()), "client_updated_at": now.isoformat(), "payload": payload}
iso = now.isoformat()
proj = mut("projects", {"title_enc": "Launch", "status": "active"})
rows = {
    "T06": [proj, mut("tasks", {"title_enc": "Write spec", "priority": "high"}),
            mut("goals", {"title_enc": "Ship v1", "project_id": proj["id"], "status": "active", "progress_pct": 10})],
    "T07": [mut("calendar_events", {"title_enc": "Standup", "start_time": iso, "end_time": iso, "all_day": False}),
            mut("finance_records", {"type": "expense", "amount": 12.5, "category": "food", "occurred_at": iso}),
            mut("health_records", {"record_date": iso, "water_ml": 500, "sleep_minutes": 420})],
}
for area, muts in rows.items():
    for m in muts:
        r = call(area, f"sync push {m['table']}", "POST", "/api/v3/sync", json={"mutations": [m]},
                 check=lambda r: all(x["status"] in ("applied", "ok", "created", "updated") for x in J(r)) or J(r))
r = call("T06", "sync pull", "GET", "/api/v3/sync")
if r is not None and r.status_code == 200:
    d = J(r)["data"]
    for t in ["projects", "tasks", "goals"]:
        rec("T06", f"sync pull returns {t}", r, len(d.get(t, [])) >= 1, f"{t}: {len(d.get(t, []))} rows")
    for t in ["calendar_events", "finance_records", "health_records"]:
        rec("T07", f"sync pull returns {t}", r, len(d.get(t, [])) >= 1, f"{t}: {len(d.get(t, []))} rows")
rb = call("T12", "sync pull as B is empty", "GET", "/api/v3/sync", "b",
          check=lambda r: sum(len(v) for v in J(r)["data"].values()) == 0 or "LEAK: B pulled A's rows")
# conflict / idempotency / delete
tid = rows["T06"][1]["id"]
old = (now - dt.timedelta(days=1)).isoformat()
call("T12", "stale write rejected as conflict", "POST", "/api/v3/sync",
     json={"mutations": [{"table": "tasks", "op": "upsert", "id": tid, "client_updated_at": old, "payload": {"title_enc": "OLD"}}]},
     check=lambda r: J(r)[0]["status"] not in ("applied",) or f"stale write applied: {J(r)}")
call("T12", "idempotent replay", "POST", "/api/v3/sync", json={"mutations": [rows["T06"][1]]})
call("T12", "B cannot overwrite A's task", "POST", "/api/v3/sync", "b",
     json={"mutations": [{"table": "tasks", "op": "upsert", "id": tid, "client_updated_at": (now + dt.timedelta(minutes=5)).isoformat(), "payload": {"title_enc": "HIJACK"}}]},
     check=lambda r: J(r)[0]["status"] != "applied" or f"B overwrote A's row: {J(r)}")
call("T12", "delete tombstone", "POST", "/api/v3/sync",
     json={"mutations": [{"table": "tasks", "op": "delete", "id": tid, "client_updated_at": (now + dt.timedelta(minutes=1)).isoformat()}]})
call("T12", "unknown table rejected", "POST", "/api/v3/sync", expect=(200, 400, 422),
     json={"mutations": [mut("users", {"email": "x"})]},
     check=lambda r: r.status_code != 200 or J(r)[0]["status"] != "applied" or "unknown table applied")
call("T06", "agent task (async goal)", "POST", "/api/v3/agents/tasks", expect=(200,201,202), json={"goal": "Summarise my tasks"})
call("T06", "agent tasks list", "GET", "/api/v3/agents/tasks")

# ---------- T08 automations / agents / models ----------
call("T08", "models list", "GET", "/api/v3/models")
call("T08", "tools list", "GET", "/api/v3/tools")
call("T08", "agents list", "GET", "/api/v3/agents")
r = call("T08", "custom agent create", "POST", "/api/v3/agents", json={"name": f"helper-{uuid.uuid4().hex[:5]}", "base_agent": "analyst", "instruction": "be brief"})
aid = None
if r is not None and r.status_code in (200, 201):
    aid = J(r).get("id") or J(r).get("agent_id") or J(r).get("name")
if aid:
    call("T08", "custom agent get", "GET", f"/api/v3/agents/{aid}")
    call("T08", "B cannot see A's agent", "GET", f"/api/v3/agents/{aid}", "b", expect=(403, 404))
    call("T08", "custom agent delete", "DELETE", f"/api/v3/agents/{aid}")
call("T08", "agent runs", "GET", "/api/v3/agents/runs")
call("T08", "agents pause/resume", "POST", "/api/v3/agents/pause")
call("T08", "agents resume", "POST", "/api/v3/agents/resume")
call("T08", "approvals list", "GET", "/api/v3/approvals")
call("T08", "automation analyze-email", "POST", "/api/v3/automation/analyze-email", json={"subject": "Invoice", "sender": "x@y.com", "body": "Please pay by Friday"})
call("T08", "automation analyze-issue", "POST", "/api/v3/automation/analyze-issue", json={"title": "Crash", "body": "App crashes on login"})
call("T08", "model-settings get", "GET", "/api/v3/me/model-settings")
call("T08", "model-settings put", "PUT", "/api/v3/me/model-settings", json={"routing_policy": "local_first"})
call("T08", "code complete", "POST", "/api/v3/complete", json={"prefix": "def add(a, b):\n    return ", "language": "python"})

# ---------- T09 engineering ----------
call("T09", "host status (daemon)", "GET", "/api/v3/host/status")
call("T09", "host folders (user -> 403 by design)", "GET", "/api/v3/host/folders", expect=(403,))
call("T09", "host folders (developer, no daemon)", "GET", "/api/v3/host/folders", "dev", expect=(200,409,503))
call("T09", "engineering policy", "GET", "/api/v3/engineering/policy")
call("T09", "engineering consent", "GET", "/api/v3/engineering/consent")
call("T09", "engineering workspaces list", "GET", "/api/v3/engineering/workspaces")
call("T09", "engineering workspace create (developer)", "POST", "/api/v3/engineering/workspaces", "dev", json={"repo": "octocat/Hello-World"})
call("T09", "engineering runs", "GET", "/api/v3/engineering/runs")
call("T09", "github status", "GET", "/api/v3/integrations/github/status")
call("T09", "engineer consent (developer)", "POST", "/api/v3/engineering/consent", "dev", json={"notice_version": "2026-11-17"})
call("T09", "engineer chat turn (developer)", "POST", "/api/v3/chat", "dev", json={"message": "list files", "agent": "engineer"})
call("T09", "github connect url", "GET", "/api/v3/integrations/github/connect", expect=(200, 302, 307))
call("T09", "cloud sessions list (developer)", "GET", "/api/v3/cloud/sessions", "dev")
call("T09", "cloud session create (developer)", "POST", "/api/v3/cloud/sessions", "dev", json={"repo": "octocat/Hello-World"})
call("T09", "remote desktops", "GET", "/api/v3/remote/desktops")
call("T09", "remote sessions", "GET", "/api/v3/remote/sessions")
call("T09", "remote pair key", "POST", "/api/v3/remote/pair/keys", json={})

# ---------- T10 workspaces / teams / analytics ----------
r = call("T10", "workspace create", "POST", "/api/v3/workspaces", json={"name": "Team A"})
wid = (J(r) if r is not None and r.status_code in (200, 201) else {}).get("id") or (J(r) if r is not None and r.status_code in (200, 201) else {}).get("workspace_id")
call("T10", "workspaces list", "GET", "/api/v3/workspaces")
if wid:
    call("T10", "workspace members", "GET", f"/api/v3/workspaces/{wid}/members")
    r = call("T10", "workspace invite", "POST", f"/api/v3/workspaces/{wid}/invites", json={"email": "b@test.local", "role": "member"})
    token = None
    if r is not None and r.status_code in (200, 201):
        token = J(r).get("token") or J(r).get("invite_token")
    call("T10", "B cannot list A's members", "GET", f"/api/v3/workspaces/{wid}/members", "b", expect=(403, 404))
    if token:
        call("T10", "B accepts invite", "POST", "/api/v3/workspaces/invites/accept", "b", json={"token": token})
        call("T10", "B now sees members", "GET", f"/api/v3/workspaces/{wid}/members", "b")
    else:
        R.append({"area": "T10", "name": "invite token returned", "code": "-", "ok": False, "note": f"no token in invite response: {r.text[:150] if r is not None else ''}"})
    call("T10", "workspace plan", "GET", f"/api/v3/workspaces/{wid}/plan")
    call("T10", "workspace billing", "GET", f"/api/v3/workspaces/{wid}/billing")
    call("T10", "shared conversations", "GET", f"/api/v3/workspaces/{wid}/shared-conversations")
call("T10", "usage summary", "GET", "/api/v3/usage/summary")
call("T10", "usage turns", "GET", "/api/v3/usage/turns")
call("T10", "me usage", "GET", "/api/v3/me/usage")
call("T10", "me usage history", "GET", "/api/v3/me/usage/history")
call("T10", "plans catalogue", "GET", "/api/v3/plans")

# ---------- T11 settings & feedback ----------
call("T11", "notification-settings get", "GET", "/api/v3/me/notification-settings")
call("T11", "notification-settings put", "PUT", "/api/v3/me/notification-settings", json={"push_enabled": False})
call("T11", "feedback list", "GET", "/api/v3/feedback")
call("T11", "data keys", "GET", "/api/v3/keys/data")
call("T11", "learning log (user -> 403 admin-only)", "POST", "/api/v3/learning/log", expect=(403,), json={"prompt": "p", "response": "r", "rating": 1})

# ---------- T13 web-facing backend (CORS / headers) ----------
r = c.options("/api/v3/chat", headers={"Origin": "https://web.aureon-ai.tech", "Access-Control-Request-Method": "POST"})
rec("T13", "CORS preflight from web origin", r, r.status_code in (200, 204) and "access-control-allow-origin" in r.headers, str(dict(r.headers))[:200])
r = c.get("/health/live")
need = ["x-content-type-options", "x-frame-options", "referrer-policy"]
rec("T13", "security headers on responses", r, all(h in r.headers for h in need), f"missing: {[h for h in need if h not in r.headers]}")

# ---------- T14 cross-cutting security ----------
H["a_json"]={**H["a"], "Content-Type": "application/json"}
call("T14", "NUL in body refused or stripped", "POST", "/api/v3/chat", "a_json", expect=(200, 400, 422), check=lambda r: r.status_code!=200 or "\\u0000" not in r.text, content=b'{"message":"a\\u0000b"}')
call("T14", "oversized message refused", "POST", "/api/v3/chat", expect=(413, 422), json={"message": "x" * 300_000})
call("T14", "user cannot reach admin", "GET", "/api/v3/admin/users", "a", expect=(401, 403, 404))
call("T14", "metrics gated or open in dev", "GET", "/metrics", "anon", expect=(200, 401, 404))
call("T14", "Arabic text round-trips", "POST", "/api/v3/memory", json={"content": "اسمي أنس وأحب القهوة"}, check=lambda r: True)
call("T14", "Arabic stored", "GET", "/api/v3/memory", check=lambda r: "القهوة" in r.text or "Arabic not returned")

# ---------- T15 admin console backend ----------
for p in ["/api/v3/admin/me","/api/v3/admin/users","/api/v3/admin/status","/api/v3/admin/audit","/api/v3/admin/models","/api/v3/admin/approvals","/api/v3/admin/operators","/api/v3/admin/customers","/api/v3/admin/scorecard","/api/v3/admin/model-monitor","/api/v3/admin/control/overview","/api/v3/admin/control/monitoring","/api/v3/admin/service-keys","/api/v3/admin/indexes","/api/v3/admin/connectors",
          "/api/v3/admin/learning/jobs"]:
    call("T15", f"admin GET {p.split('/admin/')[1]}", "GET", p, "adm", expect=(200,))

# duplicate email under a new subject (returning customer under a new Firebase uid)
H["dup"]={"Authorization": f"Bearer {tok(str(uuid.uuid4()), 'a@test.local')}", "X-Device-Attestation": "aura_dev_attestation"}
call("T02", "same email, new uid -> clean error (not 500)", "GET", "/api/v3/me", "dup", expect=(200,401,403,409))
call("T12", "same email, new uid -> sync not 500", "GET", "/api/v3/sync", "dup", expect=(200,401,403,409))
# ---------- T02 account deletion last ----------
call("T02", "account delete (B)", "POST", "/api/v3/account/delete", "b", json={"confirm": "DELETE"})

json.dump(R, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)
fails = [x for x in R if not x["ok"]]
print(f"total={len(R)} pass={len(R)-len(fails)} fail={len(fails)}")
for x in R:
    print(("OK  " if x["ok"] else "FAIL"), x["area"], x["code"], x["name"], "|", (x["note"] or "")[:230])
