"""Daily tracking: meals eaten, water, weight, streaks, badges and the shopping list.

Badges reward showing up (logging, drinking water, weighing in), never the number on the
scale: praising weight loss or low intake is not safe for every client.
"""
import re
from datetime import date, datetime, timedelta, timezone

import calc
import db

GLASS_ML = 250


class ProgressError(ValueError):
    pass


def parse_date(value, today_only=False) -> str:
    """Validate a YYYY-MM-DD date sent by the browser (the client's own local date)."""
    try:
        d = date.fromisoformat(str(value))
    except ValueError:
        raise ProgressError("Invalid date.")
    today = datetime.now(timezone.utc).date()
    if d > today + timedelta(days=1):              # time zones can be up to a day ahead of UTC
        raise ProgressError("The date can't be in the future.")
    if today_only and d < today - timedelta(days=1):
        raise ProgressError("Only today can be changed.")
    if d < today - timedelta(days=3650):
        raise ProgressError("That date is too far back.")
    return d.isoformat()


def water_goal(client: dict) -> int:
    """Glasses of 250 ml per day."""
    try:
        return max(4, round(calc.compute(client)["water_l"] * 1000 / GLASS_ML))
    except calc.ValidationError:
        return 8


# ---------- streaks and badges ----------
def _streaks(active: set[str], today: str) -> tuple[int, int]:
    """(current, best) runs of days in a row. Today still counts as open until it's over."""
    day = date.fromisoformat(today)
    if day.isoformat() not in active:
        day -= timedelta(days=1)
    current = 0
    while day.isoformat() in active:
        current += 1
        day -= timedelta(days=1)
    best = run = 0
    prev = None
    for d in sorted(date.fromisoformat(x) for x in active):
        run = run + 1 if prev and d - prev == timedelta(days=1) else 1
        best, prev = max(best, run), d
    return current, best


def _badges(logs, weights, best, goal):
    return [
        {"id": id_, "name": name, "hint": hint, "earned": bool(earned)} for id_, name, hint, earned in [
            ("first", "First bite", "Tick off your first meal", any(x["meals"] for x in logs)),
            ("perfect", "Full plate", "Tick off every meal in a day",
             any(x["total"] and len(x["meals"]) == x["total"] for x in logs)),
            ("water", "Well watered", "Reach your water goal", any(x["water"] >= goal for x in logs)),
            ("streak3", "Taking root", "Track 3 days in a row", best >= 3),
            ("streak7", "In season", "Track 7 days in a row", best >= 7),
            ("streak30", "Evergreen", "Track 30 days in a row", best >= 30),
            ("weigh1", "Starting point", "Log your weight once", len(weights) >= 1),
            ("weigh5", "Keeping track", "Log your weight 5 times", len(weights) >= 5),
        ]]


def overview(cid: int, today: str) -> dict:
    client = db.get_client(cid)
    logs, weights, goal = db.list_logs(cid), db.list_weights(cid), water_goal(client)
    current, best = _streaks({x["date"] for x in logs if x["meals"]}, today)
    by_date = {x["date"]: x for x in logs}
    first = date.fromisoformat(today) - timedelta(days=13)
    days = []
    for i in range(14):
        d = (first + timedelta(days=i)).isoformat()
        x = by_date.get(d)
        days.append({"date": d, "done": len(x["meals"]) if x else 0, "total": x["total"] if x else 0,
                     "kcal": round(x["kcal"]) if x else 0, "water": x["water"] if x else 0})
    return {"today": by_date.get(today), "streak": current, "best_streak": best, "water_goal": goal,
            "weights": weights, "days": days, "badges": _badges(logs, weights, best, goal)}


def current_day(cid: int, today: str) -> tuple[dict | None, int]:
    """(plan, day position) the client is on: the day they chose today, else counted from the sharing date."""
    shared = [p["id"] for p in db.list_plans(cid) if p["shared"]]
    if not shared:
        return None, 0
    log = db.get_log(cid, today)
    if log and log["plan_id"] in shared:
        plan = db.get_plan(log["plan_id"])
        if log["day"] < len(plan["days"]):
            return plan, log["day"]
    plan = db.get_plan(shared[0])
    start = date.fromisoformat((plan.get("shared_at") or plan["created"])[:10])
    return plan, (date.fromisoformat(today) - start).days % len(plan["days"])


# ---------- writing ----------
def _whole(value, lo, hi, name) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
        raise ProgressError(f"Invalid {name}.")
    return value


def update_log(cid: int, body: dict):
    """Save today's ticked meals and/or water. Calories always come from the saved plan."""
    day_key = parse_date(body.get("date"), today_only=True)
    log = db.get_log(cid, day_key) or {"date": day_key, "plan_id": None, "day": None, "meals": [],
                                       "total": 0, "kcal": 0, "water": 0}
    if "water" in body:
        log["water"] = _whole(body["water"], 0, 40, "water amount")
    if "meals" in body:
        plan = db.get_plan(body.get("plan_id")) if isinstance(body.get("plan_id"), int) else None
        if not plan or plan["client_id"] != cid or not plan.get("shared"):
            raise ProgressError("Plan not found.")
        day = _whole(body.get("day"), 0, len(plan["days"]) - 1, "day")
        meals = plan["days"][day]["meals"]
        if not isinstance(body["meals"], list):
            raise ProgressError("Invalid meals.")
        ticked = sorted({_whole(i, 0, len(meals) - 1, "meal") for i in body["meals"]})
        log.update(plan_id=plan["id"], day=day, meals=ticked, total=len(meals),
                   kcal=round(sum(meals[i]["totals"]["calories"] for i in ticked), 1))
    db.save_log(cid, log)


def add_weight(cid: int, body: dict, by_client=True):
    day_key = parse_date(body.get("date"))
    try:
        kg = round(float(body.get("kg")), 1)
    except (TypeError, ValueError):
        raise ProgressError("Enter your weight as a number.")
    if not 25 <= kg <= 350:
        raise ProgressError("Weight must be between 25 and 350 kg.")
    db.save_weight(cid, day_key, kg, by_client)


# ---------- shopping list ----------
# First match wins. Matched against the English USDA search term, so it also works for Arabic plans.
AISLES = [
    ("Pantry", ["oil", "honey", "spices", "sesame", "peanut butter", "almond", "walnut", "pistachio", "nuts",
                "hummus", "olives", "pickles", "canned", "popcorn", "dates", "juice"]),
    ("Dairy & eggs", ["milk", "yogurt", "cheese", "egg", "butter"]),
    ("Meat & fish", ["chicken", "beef", "lamb", "pork", "turkey", "fish", "salmon", "tuna", "tilapia", "shrimp"]),
    ("Grains & legumes", ["bread", "pita", "rice", "oats", "bulgur", "quinoa", "pasta", "lentil", "chickpea",
                          "broadbeans", "beans white", "wheat", "freekeh", "couscous"]),
    ("Fruit", ["apple", "banana", "orange", "pear", "strawberry", "strawberries", "berries", "grape", "melon", "mango", "peach"]),
]
COOKED = ("cooked", "roasted", "boiled", "baked", "grilled", "scrambled")


def _has(words, term: str) -> bool:
    """Whole words only (plurals allowed): 'oil' is not in 'boiled', 'egg' is not in 'eggplant'."""
    return any(re.search(rf"\b{w}(s|es)?\b", term) for w in words)


def _aisle(term: str) -> str:
    if _has(("tuna", "salmon", "sardine"), term):      # canned fish belongs with fish
        return "Meat & fish"
    for name, words in AISLES:
        if _has(words, term):
            return name
    return "Vegetables & herbs"


def shopping_list(plan: dict) -> list[dict]:
    """Every food in the plan added up and grouped by shop aisle."""
    foods = {}
    for day in plan["days"]:
        for meal in day["meals"]:
            for it in meal["items"]:
                if not it.get("grams"):
                    continue
                term = (it.get("search_term") or it["food"]).lower()
                row = foods.setdefault((it["food"], term), {
                    "food": it["food"], "grams": 0, "aisle": _aisle(term),
                    "cooked": _has(COOKED, term) and not _has(["egg"], term)})
                row["grams"] += it["grams"]
    order = ["Vegetables & herbs", "Fruit", "Meat & fish", "Dairy & eggs", "Grains & legumes", "Pantry"]
    out = []
    for aisle in order:
        items = sorted((f for f in foods.values() if f["aisle"] == aisle), key=lambda f: -f["grams"])
        if items:
            out.append({"aisle": aisle, "items": [{"food": f["food"], "grams": round(f["grams"]),
                                                   "cooked": f["cooked"]} for f in items]})
    return out


# ---------- the nutritionist's home page ----------
def dashboard(today: str) -> dict:
    clients, unread, active = db.list_clients(), db.unread_counts("client"), db.last_active()
    t = date.fromisoformat(today)
    attention, without_plan, active_week = [], 0, 0
    for c in clients:
        cid, last = c["id"], active.get(c["id"])
        shared = any(p["shared"] for p in db.list_plans(cid))
        idle = (t - date.fromisoformat(last)).days if last else None
        active_week += idle is not None and idle < 7
        without_plan += not shared
        if n := unread.get(cid):
            reason, kind = f"{n} unread question{'s' if n > 1 else ''}", "question"
        elif c.get("new_signup"):
            reason, kind = "New sign-up, profile to fill in", "new"
        elif not shared:
            reason, kind = "No plan shared yet", "plan"
        elif idle is not None and idle >= 3:
            reason, kind = f"Nothing tracked for {idle} days", "idle"
        else:
            continue
        attention.append({"id": cid, "name": c["name"], "reason": reason, "kind": kind})
    attention.sort(key=lambda a: ["question", "new", "plan", "idle"].index(a["kind"]))
    return {"clients": len(clients), "active_week": active_week, "unread": sum(unread.values()),
            "without_plan": without_plan, "attention": attention}
