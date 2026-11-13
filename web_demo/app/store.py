"""In-memory data store, seeded at startup. Restarting the server resets all data."""
import itertools
import random
import uuid
from .core import hash_password, now_iso

USERS = {}          # id -> user
PROJECTS = {}
TASKS = {}
REQUESTS = {}       # workflow requests (wizard)
DOCUMENTS = {}      # document lifecycle đa-role (draft->issued->accepted)
APPROVALS = {}
FILES = {}
REPORTS = {}
INVOICES = {}
PAY_METHODS = {}
NOTIFS = {}         # user_id -> [notification]
SESSIONS = {}       # user_id -> [session]
CHALLENGES = {}     # 2FA challenges
RESET_TOKENS = {}
AUDIT_LOGS = []
ACTIVITY = {}       # scope (project/user) -> [events]
FLAGS = {}
SETTINGS = {}
JOBS = {}
SHARES = {}         # share token -> file id
SEARCH_HISTORY = []
CONTACT_MSGS = []
ANNOUNCEMENTS = []
CHANGELOG = []

_counters = {}


def new_id(prefix: str) -> str:
    return "%s-%d" % (prefix, next(_counters.setdefault(prefix, itertools.count(1001))))


def audit(actor, action, target="", detail=""):
    AUDIT_LOGS.insert(0, {
        "id": new_id("log"), "ts": now_iso(),
        "actor": actor["name"] if isinstance(actor, dict) else str(actor),
        "actor_id": actor["id"] if isinstance(actor, dict) else "",
        "action": action, "target": target, "detail": detail,
        "ip": "127.0.0.1",
    })


def notify(user_id, title, body="", level="info"):
    NOTIFS.setdefault(user_id, []).insert(0, {
        "id": new_id("ntf"), "ts": now_iso(), "title": title,
        "body": body, "level": level, "read": False,
    })


def add_activity(scope, actor, verb, target=""):
    ACTIVITY.setdefault(scope, []).insert(0, {
        "id": new_id("act"), "ts": now_iso(),
        "actor": actor["name"] if isinstance(actor, dict) else str(actor),
        "verb": verb, "target": target,
    })


def create_session(user_id: str, device: str = "web") -> str:
    sid = uuid.uuid4().hex[:16]
    SESSIONS.setdefault(user_id, []).append({
        "id": sid, "device": device, "ip": "127.0.0.1",
        "created_at": now_iso(), "last_seen": now_iso(),
    })
    return sid


def revoke_session(user_id: str, sid: str) -> bool:
    sessions = SESSIONS.get(user_id, [])
    for s in sessions:
        if s["id"] == sid:
            sessions.remove(s)
            return True
    return False


def public_user(u: dict) -> dict:
    return {k: u[k] for k in ("id", "email", "name", "role", "status", "department",
                              "phone", "created_at", "last_login", "twofa") if k in u}


# ---------------------------------------------------------------- seed data
def seed():
    random.seed(42)
    USERS.clear(); PROJECTS.clear(); TASKS.clear(); REQUESTS.clear()
    DOCUMENTS.clear()
    APPROVALS.clear(); FILES.clear(); REPORTS.clear(); INVOICES.clear()
    PAY_METHODS.clear(); NOTIFS.clear(); SESSIONS.clear(); AUDIT_LOGS.clear()
    ACTIVITY.clear(); FLAGS.clear(); SETTINGS.clear(); JOBS.clear()
    ANNOUNCEMENTS.clear(); CHANGELOG.clear(); SHARES.clear(); CHALLENGES.clear()

    people = [
        ("admin@demo.local",   "Admin Demo",   "admin",   "IT",       "admin123",   False, "active"),
        ("manager@demo.local", "Mai Nguyen",   "manager", "Delivery", "manager123", False, "active"),
        ("analyst@demo.local", "An Tran",      "analyst", "Delivery", "analyst123", True,  "active"),
        ("auditor@demo.local", "Audit Le",     "auditor", "Compliance", "auditor123", False, "active"),
        ("analyst2@demo.local", "Binh Pham",   "analyst", "Delivery", "analyst123", False, "active"),
        ("manager2@demo.local", "Hung Vu",     "manager", "Delivery", "manager123", False, "active"),
        ("guest@demo.local",   "Khach Visit",  "guest",   "-",        "guest123",   False, "active"),
        ("thao@demo.local",    "Thao Do",      "analyst", "Data",     "analyst123", False, "active"),
        ("cuong@demo.local",   "Cuong Bui",    "analyst", "Data",     "analyst123", False, "disabled"),
        ("lan@demo.local",     "Lan Nguyen",   "manager", "Finance",  "manager123", False, "active"),
        ("hoang@demo.local",   "Hoang Ly",     "analyst", "Security", "analyst123", False, "active"),
        ("old@demo.local",     "Old Staff",    "analyst", "IT",       "analyst123", False, "disabled"),
    ]
    for email, name, role, dept, pwd, twofa, status in people:
        uid = new_id("usr")
        USERS[uid] = {
            "id": uid, "email": email, "name": name, "role": role,
            "department": dept, "phone": "090" + str(random.randint(1000000, 9999999)),
            "password": hash_password(pwd), "twofa": twofa, "status": status,
            "created_at": now_iso(), "last_login": now_iso(),
        }

    project_names = [
        ("Website Revamp", "Rebuild marketing site", "active", 65),
        ("Mobile App v2", "Second gen mobile app", "active", 40),
        ("Data Pipeline", "ETL modernization", "active", 80),
        ("Security Audit", "Internal pentest & audit", "active", 55),
        ("CRM Migration", "Migrate legacy CRM", "paused", 25),
        ("AI Chatbot", "Customer support bot", "active", 10),
        ("Infra Upgrade", "K8s cluster upgrade", "archived", 100),
        ("Marketing Site", "Landing pages", "archived", 100),
    ]
    analysts = [u for u in USERS.values() if u["role"] == "analyst" and u["status"] == "active"]
    managers = [u for u in USERS.values() if u["role"] == "manager"]
    for i, (name, desc, status, progress) in enumerate(project_names):
        pid = new_id("prj")
        owner = managers[i % len(managers)]
        members = [owner["id"]] + [a["id"] for a in random.sample(analysts, k=2)]
        PROJECTS[pid] = {
            "id": pid, "name": name, "description": desc, "status": status,
            "progress": progress, "budget": random.randint(20, 200) * 1000,
            "owner_id": owner["id"], "members": members,
            "created_at": now_iso(), "deadline": "2026-12-31",
        }

    task_titles = [
        "Design login page", "Fix broken API pagination", "Write unit tests",
        "Migrate database schema", "Review PR #42", "Setup CI pipeline",
        "Draft security policy", "Implement export feature", "Update dependencies",
        "Optimize slow queries", "Prepare demo environment", "Write API docs",
        "Configure monitoring alerts", "Refactor auth module", "Cleanup legacy code",
    ]
    statuses = ["draft", "in_progress", "review", "done", "blocked"]
    priorities = ["low", "medium", "high", "critical"]
    tid_seq = itertools.count(3001)
    for pid, p in PROJECTS.items():
        for _ in range(random.randint(4, 7)):
            tid = "t-%d" % next(tid_seq)
            assignee = random.choice(p["members"])
            status = random.choice(statuses)
            TASKS[tid] = {
                "id": tid, "project_id": pid, "title": random.choice(task_titles),
                "description": "Auto-seeded task for demo purposes.",
                "assignee": assignee, "reporter": p["owner_id"],
                "status": status, "priority": random.choice(priorities),
                "due": "2026-12-%02d" % random.randint(1, 28),
                "created_at": now_iso(), "watchers": [assignee],
                "comments": [], "history": [
                    {"ts": now_iso(), "actor": "system", "event": "created"},
                ],
                "time_entries": [],
            }

    for i in range(12):
        iid = new_id("inv")
        INVOICES[iid] = {
            "id": iid, "number": "INV-2026-%03d" % (i + 1),
            "amount": random.randint(5, 50) * 1000,
            "status": random.choice(["paid", "due", "overdue", "paid"]),
            "issued": "2026-%02d-01" % random.randint(1, 10),
            "due": "2026-%02d-15" % random.randint(1, 12),
            "items": [{"desc": "Platform subscription", "qty": 1}],
        }
    PAY_METHODS["pm-001"] = {"id": "pm-001", "brand": "Visa", "last4": "4242", "exp": "12/2028"}
    PAY_METHODS["pm-002"] = {"id": "pm-002", "brand": "MasterCard", "last4": "5100", "exp": "06/2027"}

    for i in range(4):
        aid = new_id("ann")
        ANNOUNCEMENTS.append({
            "id": aid, "title": "Announcement #%d" % (i + 1),
            "body": "Public announcement body %d. This is a demo environment for API crawler testing." % (i + 1),
            "published": now_iso(),
        })
    for v, date, lines in [
        ("1.4.0", "2026-11-01", ["Add export endpoints", "New approval flow"]),
        ("1.3.2", "2026-10-15", ["Fix pagination bug", "Improve error messages"]),
        ("1.3.0", "2026-09-20", ["Billing module", "Feature flags"]),
        ("1.2.0", "2026-08-10", ["Task state machine", "File sharing"]),
        ("1.1.0", "2026-07-01", ["Initial public release"]),
    ]:
        CHANGELOG.append({"version": v, "date": date, "changes": lines})

    FLAGS.update({"new_dashboard": True, "beta_reports": False,
                  "ai_suggest": False, "maintenance_banner": False})
    SETTINGS.update({"org_name": "SAS Demo Corp", "max_upload_mb": 25,
                     "session_timeout_min": 480, "maintenance_mode": False,
                     "allow_registration": True})
    for i in range(5):
        jid = new_id("job")
        JOBS[jid] = {"id": jid, "name": ["email-digest", "backup", "index-rebuild",
                                         "report-cleanup", "webhook-dispatch"][i],
                     "status": ["done", "done", "failed", "running", "queued"][i],
                     "progress": [100, 100, 40, 65, 0][i], "updated_at": now_iso()}

    # ------------------------------------------------ document lifecycle seed
    # Gieo vài tài liệu ở các trạng thái khác nhau để endpoint điều kiện có thể
    # lộ ra ngay (không phải lúc nào cũng cần agent tự đi từ draft).
    _active_analysts = [u for u in USERS.values()
                        if u["role"] == "analyst" and u["status"] == "active"]
    _doc_seed = [
        ("Hợp đồng dịch vụ Q4", "contract", "draft"),
        ("Đề xuất ngân sách 2027", "proposal", "pending_review"),
        ("Chính sách bảo mật nội bộ", "policy", "reviewed"),
        ("Biên bản nghiệm thu giai đoạn 1", "report", "approved"),
        ("Hợp đồng NDA đối tác", "contract", "issued"),
    ]
    for i, (title, dtype, status) in enumerate(_doc_seed):
        owner = _active_analysts[i % len(_active_analysts)]
        did = new_id("doc")
        doc = {
            "id": did, "title": title, "type": dtype, "status": status,
            "owner_id": owner["id"], "owner_name": owner["name"],
            "body": "Nội dung tài liệu demo cho %s." % title,
            "created_at": now_iso(), "updated_at": now_iso(),
            "review_note": None, "approved_by": None,
            "download_token": uuid.uuid4().hex if status == "issued" else None,
            "issued_at": now_iso() if status == "issued" else None,
            "accepted_at": None,
            "history": [{"ts": now_iso(), "actor": "system", "event": "seeded",
                         "to_state": status}],
        }
        DOCUMENTS[did] = doc

    audit({"name": "system", "id": "system"}, "seed", "database", "Seeded demo data at startup")
