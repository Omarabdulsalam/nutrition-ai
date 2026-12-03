"""The nutritionist's tools: appointments, client table, inbox, group messages, saved replies,
backups, and the data behind the printable booklet."""
import json
import os
import re
import sqlite3
import tempfile
from datetime import date, datetime, timedelta

import db
import progress
from progress import ProgressError

KINDS = ("clinic", "online", "phone")
STATUSES = ("planned", "done", "missed", "cancelled")
STYLES = ("garden", "pomegranate", "aubergine")


def clean_text(value, limit: int, empty: str | None = None) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text and empty:
        raise ProgressError(empty)
    if len(text) > limit:
        raise ProgressError(f"Keep it under {limit} characters.")
    return text


def iso(value) -> str:
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise ProgressError("Invalid date.")


# ---------- appointments ----------
def clean_appointment(b: dict) -> dict:
    cid = b.get("client_id")
    if not isinstance(cid, int) or isinstance(cid, bool) or not db.get_client(cid):
        raise ProgressError("Choose a client.")
    day = iso(b.get("date"))
    if abs((date.fromisoformat(day) - date.today()).days) > 1100:
        raise ProgressError("Choose a date within the next three years.")
    time = str(b.get("time") or "")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", time):
        raise ProgressError("Choose a time.")
    minutes = b.get("minutes", 30)
    if not isinstance(minutes, int) or isinstance(minutes, bool) or not 5 <= minutes <= 480:
        raise ProgressError("The length must be between 5 minutes and 8 hours.")
    kind, status = b.get("kind", "clinic"), b.get("status", "planned")
    if kind not in KINDS or status not in STATUSES:
        raise ProgressError("Invalid appointment.")
    return {"client_id": cid, "date": day, "time": time, "minutes": minutes, "kind": kind, "status": status,
            "note": clean_text(b.get("note"), 300)}


def _span(a: dict) -> tuple[datetime, datetime]:
    start = datetime.fromisoformat(f"{a['date']}T{a['time']}")
    return start, start + timedelta(minutes=a["minutes"])


def clash(a: dict, own_id: int | None = None) -> str | None:
    if a["status"] != "planned":
        return None
    start, end = _span(a)
    day = date.fromisoformat(a["date"])
    near = db.list_appointments((day - timedelta(days=1)).isoformat(), (day + timedelta(days=1)).isoformat())
    for other in near:
        if other["id"] == own_id or other["status"] != "planned":
            continue
        s, e = _span(other)
        if start < e and s < end:
            return f"This overlaps with {other['client_name']} at {other['time']} ({other['minutes']} min)."
    return None


def next_appointment(cid: int) -> dict | None:
    """The client's next planned appointment (one that started in the last hour still counts)."""
    now = datetime.now() - timedelta(hours=1)
    for a in db.list_appointments(now.date().isoformat(), client_id=cid):
        if a["status"] == "planned" and _span(a)[0] >= now:
            return {k: a[k] for k in ("date", "time", "minutes", "kind", "note")}
    return None


# ---------- overview of all clients ----------
def activity(today: str) -> list[dict]:
    """How many clients ticked off a meal on each of the last 14 days."""
    first = date.fromisoformat(today) - timedelta(days=13)
    days = {(first + timedelta(days=i)).isoformat(): set() for i in range(14)}
    for log in db.logs_between(first.isoformat(), today):
        if log["meals"] and log["date"] in days:
            days[log["date"]].add(log["client_id"])
    return [{"date": d, "clients": len(ids)} for d, ids in days.items()]


def table(today: str) -> list[dict]:
    unread, active, logins = db.unread_counts("client"), db.last_active(), db.account_client_ids()
    upcoming = {}
    for a in db.list_appointments(today):
        if a["status"] == "planned":
            upcoming.setdefault(a["client_id"], f"{a['date']} {a['time']}")
    rows = []
    for c in db.list_clients():
        cid, seen = c["id"], progress.overview(c["id"], today)
        weights, last = seen["weights"], active.get(c["id"])
        month = (date.fromisoformat(today) - timedelta(days=30)).isoformat()
        recent = [w for w in weights if w["date"] >= month]
        rows.append({
            "id": cid, "name": c["name"], "phone": c.get("phone") or "", "email": c.get("email") or "",
            "goal": c.get("goal") or "", "new": bool(c.get("new_signup")), "login": cid in logins,
            "shared": any(p["shared"] for p in db.list_plans(cid)), "unread": unread.get(cid, 0),
            "last_active": last, "quiet_days": (date.fromisoformat(today) - date.fromisoformat(last)).days if last else None,
            "tracked": sum(1 for d in seen["days"] if d["done"]), "streak": seen["streak"],
            "weight": weights[-1]["kg"] if weights else None,
            "change": round(recent[-1]["kg"] - recent[0]["kg"], 1) if len(recent) > 1 else None,
            "appointment": upcoming.get(cid)})
    return rows


# ---------- messages ----------
def inbox() -> list[dict]:
    names, unread = {c["id"]: c["name"] for c in db.list_clients()}, db.unread_counts("client")
    rows = [{"id": m["client_id"], "name": names.get(m["client_id"], ""), "text": m["text"][:140], "sender": m["sender"],
             "created": m["created"], "unread": unread.get(m["client_id"], 0)} for m in db.last_messages()]
    return sorted(rows, key=lambda r: not r["unread"])       # unread first, each part newest first


def broadcast(ids, text) -> int:
    """Send one message to each chosen client's own private chat. Only clients with a login can read it."""
    text = clean_text(text, 2000, "Write your message first.")
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
        raise ProgressError("Choose who gets the message.")
    to = set(ids) & db.account_client_ids()
    if not to:
        raise ProgressError("None of these clients has a login, so nobody would see the message.")
    for cid in to:
        db.add_message(cid, "admin", text)
    return len(to)


DEFAULT_REPLIES = [
    "Thanks for your question! I'll look at your plan and get back to you today.",
    "Yes, that swap is fine. Keep the same amount.",
    "Please stick to the plan for now, and we'll review it at your next appointment.",
    "Great job keeping up your tracking. How are you feeling this week?",
]


def get_replies() -> list[str]:
    saved = db.get_setting("replies")
    return json.loads(saved) if saved else DEFAULT_REPLIES


def set_replies(replies) -> list[str]:
    if not isinstance(replies, list) or len(replies) > 20:
        raise ProgressError("You can save up to 20 replies.")
    clean = [t for t in (clean_text(r, 500) for r in replies) if t]
    db.set_setting("replies", json.dumps(clean, ensure_ascii=False))
    return clean


# ---------- backup ----------
def backup() -> bytes:
    """A safe copy of the database, even while it is in use. The login-signing key and admin password are left out."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        src, dst = sqlite3.connect(db.DB_PATH), sqlite3.connect(path)
        try:
            src.backup(dst)
            dst.execute("DELETE FROM settings WHERE key IN ('secret_key', 'admin_user', 'admin_hash', 'admin_env')")
            dst.commit()
            dst.execute("VACUUM")          # really removes it from the file
        finally:
            src.close()
            dst.close()
        with open(path, "rb") as f:
            return f.read()
    finally:
        os.remove(path)


# ---------- booklet ----------
def clean_booklet(b: dict) -> dict:
    out = {}
    if "message" in b:
        out["message"] = clean_text(b["message"], 700)
    if "style" in b:
        if b["style"] not in STYLES:
            raise ProgressError("Unknown booklet style.")
        out["style"] = b["style"]
    return out


def booklet(plan: dict, admin: bool) -> dict:
    client = db.get_client(plan["client_id"]) or {}
    meals = [{**d, "meals": [{"name": m["name"], "time": m.get("time"), "title": m["title"],
                              "kcal": m["totals"]["calories"],
                              "items": [{k: it.get(k) for k in ("food", "household", "grams")} for it in m["items"]]}
                             for m in d["meals"]]} for d in plan["days"]]
    return {"id": plan["id"], "editable": admin, "name": client.get("name") or "", "language": plan.get("language") or "English",
            "days": meals, "targets": plan["targets"], "notes": plan.get("notes") or [],
            "allergies": client.get("allergies") or "", "message": plan.get("message") or "",
            # each client gets their own look unless the nutritionist picks one
            "style": plan.get("style") or STYLES[plan["client_id"] % len(STYLES)],
            "water_goal": progress.water_goal(client), "shopping": progress.shopping_list(plan),
            "clinic": db.get_setting("clinic", ""), "contact": db.get_setting("contact", ""),
            "appointment": next_appointment(plan["client_id"])}
