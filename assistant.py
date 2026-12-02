"""The free chatbot. No AI service: it recognises common questions and answers them from the
app's own live data, so it can't make things up and nothing leaves this server.

It never gives medical advice. Health questions, and anything it doesn't understand, are
offered to the nutritionist instead ("forward": the page shows a button that sends them on).
"""
import difflib
import re
from datetime import date, timedelta

import requests

import calc
import clinic
import db
import planner
import progress
import quickparse
import usda

SLOTS = ("breakfast", "lunch", "dinner", "snack")
KIND_TEXT = {"clinic": "at the clinic", "online": "online", "phone": "by phone"}
GOALS = {"lose": "lose weight", "maintain": "maintain weight", "gain": "gain weight"}

# Words the typo fixer may correct to ("brekfast" -> "breakfast").
VOCAB = ("breakfast lunch dinner snack water glasses weight streak badges shopping calories protein appointment "
         "allergies allergic targets tomorrow today nutrition instead replace progress unread questions inactive "
         "attention vegetarian vegan library clients tracking").split()


def _out(text, rows=(), suggest=(), forward=False, links=()):
    return {"text": text, "rows": list(rows), "suggest": list(suggest), "forward": forward, "links": list(links)}


def _clean(text) -> str:
    """Lower-case text with simple typos fixed."""
    text = text.strip().lower().replace("’", "'") if isinstance(text, str) else ""
    if not text:
        raise progress.ProgressError("Write a question first.")
    if len(text) > 500:
        raise progress.ProgressError("Keep your question under 500 characters.")
    return text


def _fix(text: str, keep=frozenset()) -> str:
    def word(m):
        w = m.group()
        if len(w) < 5 or w in VOCAB or w in keep:
            return w
        close = difflib.get_close_matches(w, VOCAB, 1, 0.84)
        return close[0] if close else w
    return re.sub(r"[a-z]+", word, text)


def _has(text: str, *patterns) -> bool:
    """Any of these at the start of a word: 'allerg' matches allergy and allergic."""
    return any(re.search(rf"\b(?:{p})", text) for p in patterns)


def _arabic(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06ff]", text))


def _day_name(iso: str, today: str) -> str:
    diff = (date.fromisoformat(iso) - date.fromisoformat(today)).days
    if diff in (0, 1, -1):
        return {0: "today", 1: "tomorrow", -1: "yesterday"}[diff]
    d = date.fromisoformat(iso)
    return f"{d:%A} {d.day} {d:%B}"


def _n(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _slot(text: str) -> str | None:
    return next((s for s in SLOTS if _has(text, s)), None)


def _kcal(meal) -> int:
    return round(meal["totals"]["calories"])


# ---------- food facts (both chatbots) ----------
FACTS = r"(?:calories|calorie|kcal|protein|carbs?|fats?|fibre|fiber|sugar|sodium|salt|nutrition|macros)"


def _food_question(text: str) -> str | None:
    """'how many calories in 2 eggs' -> '2 eggs'"""
    m = re.search(rf"\b{FACTS}\b.*?\b(?:in|of|for|does|do)\s+(.+?)(?:\s+(?:have|has|contain))?\s*\??$", text)
    if not m:
        return None
    food = m.group(1).strip()
    if _has(food, "my ", "today", "tomorrow", "the day", "day ", "this ", "i ", "we ", "he ", "she ", "they ", *(s + r"s?\b" for s in SLOTS)):
        return None
    return food


def _facts(food: str):
    """(answer or None). Amounts without a number are normal portions."""
    rows, total = [], {k: 0.0 for k in planner.NUTRIENT_KEYS}
    for it in quickparse.parse(food):
        try:
            found = usda.lookup(it["search_term"])
        except requests.RequestException:
            return _out("I can't reach the food database right now. Please try again in a moment.")
        if not found:
            continue
        n = planner.scale(found["per_100g"], it["grams"])
        for k in total:
            total[k] += n.get(k) or 0
        rows.append(f"{it['name']}: about {round(n.get('calories') or 0)} kcal for {it['grams']:g} g "
                    f"(matched to: {found['description']})")
    if not rows:
        return None
    return _out(f"About {round(total['calories'])} kcal, with {round(total['protein_g'])} g protein, "
                f"{round(total['carbs_g'])} g carbs and {round(total['fat_g'])} g fat. "
                "Check that the food below is the one you meant.", rows)


# ======================================================================================
# Client chatbot: only this client's own data and plans shared with them
# ======================================================================================
CLIENT_TIPS = ["What's my next meal?", "How much water is left today?", "Show me other lunches", "What's on my shopping list?"]

URGENT = ("chest pain", "can't breathe", "cannot breathe", "cant breathe", "trouble breathing", "hard to breathe",
          "faint", "passed out", "unconscious", "throat (?:is )?(?:closing|swell|swollen)", "face (?:is )?swell",
          "tongue (?:is )?swell", "swell", "swollen", "hives", "allergic reaction", "anaphyla", "vomiting blood", "blood in my", "overdose", "seizure")
CRISIS = ("suicid", "kill myself", "end my life", "hurt myself", "harm myself", "self harm", "self-harm", "want to die")
EATING = ("starv", "purg", "throw up", "throwing up", "make myself (?:sick|vomit)", "laxative", "stop eating",
          "not eating", "haven't eaten", "havent eaten", "hate my body", "hate myself", "binge", "bing(?:e|ing)",
          "afraid to eat", "scared to eat", "scared of food", "guilty", "anorexi", "bulimi")
MEDICAL = ("medicine", "medication", "meds", "pills?", "tablets?", "insulin", "metformin", "ozempic", "mounjaro",
           "diabet", "blood sugar", "blood pressure", "hypertens", "cholesterol", "thyroid", "kidney", "liver", "pcos",
           "pregnan", "breastfe", "disease", "symptom", "pain", "hurts?", "ache", "headache", "dizz", "nause", "vomit",
           "diarr", "constipat", "bloat", "sick", "unwell", "ill\\b", "weak\\b", "tired", "period", "supplement",
           "vitamin", "creatine", "surgery", "doctor", "cancer", "heart")
PUSHING = ("skip(?:ping)?", "fast(?:ing)?\\b", "lose weight (?:faster|quick)", "faster", "eat less", "fewer calories",
           "less calories", "cut (?:more )?calories", "detox", "cleanse", "keto", "only (?:eat|drink)")


def client_answer(cid: int, raw, today: str, time=None, plan_id=None, day=None) -> dict:
    text = _clean(raw)
    # safety first, before any other rule can match
    if _has(text, *CRISIS):
        return _out("I'm really sorry you're feeling this way. You deserve support right now, and I'm only a simple chatbot. "
                    "Please call your local emergency number or a crisis line now, or go to someone you trust and stay with them.")
    if _has(text, *URGENT):
        return _out("This could be urgent. Please call your local emergency number or go to the nearest emergency "
                    "department now. Don't wait for an answer here.")
    if _arabic(text):
        return _out("أفهم الأسئلة بالإنجليزية فقط حالياً. يمكنك إرسال سؤالك إلى أخصائي التغذية بالزر أدناه.", forward=True)
    if _has(text, *EATING):
        return _out("Thank you for saying that. It can be hard, and you don't have to handle it alone. "
                    "Please talk to your nutritionist or a doctor, or to someone you trust. "
                    "If you feel in danger, call your local emergency number. I can send your message to your nutritionist.",
                    forward=True)
    text = _fix(text)
    asks_file = _has(text, "what are my allerg", "my allerg", "which allerg")
    if _has(text, *MEDICAL) and not asks_file:
        return _out("That's a question for your nutritionist or doctor, so I won't guess. Please don't change any medicine "
                    "or your plan because of something you read here. If you feel very unwell, get medical help. "
                    "I can send this to your nutritionist.", forward=True)
    if _has(text, *PUSHING):
        return _out("Your plan was made for you, so please don't skip meals or eat less than it says on your own. "
                    "Your nutritionist can check whether a change is right for you. Shall I send them your question?", forward=True)

    client = db.get_client(cid)
    plan, at = _client_plan(cid, today, plan_id, day)
    seen = progress.overview(cid, today)

    if asks_file or (_has(text, "allerg") and not _has(text, "can i", "could i", "is ")):
        return _out(f"Your file lists these allergies: {client['allergies']}." if client.get("allergies") else
                    "Your file has no allergies listed. If that's wrong, tell your nutritionist before you follow the plan.",
                    forward=not asks_file or not client.get("allergies"))

    if _has(text, "instead", "swap", "replace", "substitut", "alternativ", "other (?:meal|breakfast|lunch|dinner|snack)",
            "another (?:meal|breakfast|lunch|dinner|snack)", "something else", "don't like", "dont like", "change my"):
        return _swap(text, plan, at)

    m = re.search(r"\b(?:can|could|may|should) i (?:please )?(?:eat|have|drink|add|try|use)\s+(.+?)\s*\??$", text) \
        or re.search(r"\b(?:is|are)\s+(.+?)\s+(?:ok|okay|allowed|fine|good for me|safe|bad|healthy)\b", text)
    if m and not _slot(m.group(1)):
        return _can_eat(m.group(1), client, plan)

    if food := _food_question(text):
        return _facts(food) or _out(f"I couldn't find \"{food}\" in the food database. Try a simpler name, like \"2 eggs\".",
                                    suggest=["Calories in 1 banana"])

    if _has(text, "appointment", "visit", "session", "meeting", "see you", "see my nutritionist"):
        a = clinic.next_appointment(cid)
        if not a:
            return _out("You have no appointment booked. I can send your nutritionist a message to arrange one.", forward=True)
        return _out(f"Your next appointment is {_day_name(a['date'], today)} at {a['time']} ({a['minutes']} min), "
                    f"{KIND_TEXT[a['kind']]}." + (f" Note: {a['note']}" if a["note"] else ""))

    if _has(text, "water", "glass", "hydrat"):
        n, goal = (seen["today"] or {}).get("water", 0), seen["water_goal"]
        if n >= goal:
            return _out(f"You've had {_n(n, 'glass').replace('glasss', 'glasses')} today, so you've reached your goal of {goal}.")
        return _out(f"You've logged {n} of {goal} glasses today, so {goal - n} to go. One glass is 250 ml.")

    if _has(text, "streak", "badge", "in a row"):
        todo = [f"{b['name']}: {b['hint'].lower()}" for b in seen["badges"] if not b["earned"]]
        got = len(seen["badges"]) - len(todo)
        return _out(f"You're on {_n(seen['streak'], 'day')} in a row (your best is {seen['best_streak']}), and you have "
                    f"{got} of {len(seen['badges'])} badges." + (" Still to earn:" if todo else ""), todo)

    if _has(text, "my goal", "goal"):
        return _out(f"Your goal is to {GOALS[client['goal']]}." if client.get("goal") in GOALS else "Your nutritionist hasn't set a goal yet.")

    if _has(text, "weigh", "kilos?\\b", "kg\\b"):
        w = seen["weights"]
        if not w:
            return _out("You haven't logged your weight yet. You can do that on the Progress page. Once a week is enough.")
        rows = [f"{_day_name(x['date'], today).capitalize()}: {x['kg']} kg" for x in w[-5:][::-1]]
        return _out("Here are your latest entries. Weight naturally moves up and down from day to day.", rows)

    if not plan:
        if _has(text, "hi\\b", "hello", "hey\\b", "help", "what can you"):
            return _client_help()
        return _out("Your nutritionist hasn't shared a plan with you yet, so I can't answer that. "
                    "I can tell you about your water, weight and appointments, or calories in a food.", forward=True,
                    suggest=["How much water is left today?", "Calories in 2 eggs"])

    if _has(text, "shop", "buy", "grocer", "supermarket", "ingredient"):
        return _shopping(text, plan)

    if _has(text, "left\\b", "remaining", "so far", "eaten", "did i eat", "have i had"):
        meals = plan["days"][at]["meals"]
        log = seen["today"] if seen["today"] and seen["today"]["plan_id"] == plan["id"] and seen["today"]["day"] == at else None
        done = [i for i in (log["meals"] if log else []) if i < len(meals)]
        total, had = sum(_kcal(m) for m in meals), sum(_kcal(meals[i]) for i in done)
        rows = [f"{m['name']}: {m['title']} ({_kcal(m)} kcal)" for i, m in enumerate(meals) if i not in done]
        return _out(f"You've ticked off {len(done)} of {len(meals)} meals today: {had} of {total} kcal. "
                    + ("Still to come:" if rows else "That's everything for today."), rows)

    if _has(text, "target", FACTS) and not _slot(text):
        t = plan["targets"]
        return _out(f"Your daily targets are {round(t['calories'])} kcal, {round(t['protein_g'])} g protein, "
                    f"{round(t['carbs_g'])} g carbs and {round(t['fat_g'])} g fat.")

    if _has(text, "tip", "advice", "rules", "notes?\\b"):
        return _out("Here's what your nutritionist wrote for you:", plan["notes"]) if plan.get("notes") else \
            _out("Your plan has no extra notes. I can send your question to your nutritionist.", forward=True)

    if _slot(text) or _has(text, "eat", "meal", "menu", "plan", "cook", "food", "next", "today", "tomorrow", "hungry", r"day \d"):
        return _menu(text, plan, at, time)

    if _has(text, "thank", "great", "perfect", "ok\\b", "okay"):
        return _out("You're welcome!", suggest=CLIENT_TIPS[:2])
    if _has(text, "hi\\b", "hello", "hey\\b", "help", "what can you", "who are you", "good (?:morning|evening|afternoon)"):
        return _client_help()
    return _out("I don't know the answer to that one. Would you like me to send it to your nutritionist?", forward=True,
                suggest=CLIENT_TIPS[:3])


def _client_help():
    return _out("Hi! I'm a simple chatbot that knows your meal plan, targets, water, weight, shopping list and appointments. "
                "For health questions, I'll help you reach your nutritionist.", suggest=CLIENT_TIPS)


def _client_plan(cid, today, plan_id, day):
    """The plan day shown on the client's screen, checked; otherwise worked out here."""
    if isinstance(plan_id, int) and isinstance(day, int) and not isinstance(day, bool):
        p = db.get_plan(plan_id)
        if p and p["client_id"] == cid and p.get("shared") and 0 <= day < len(p["days"]):
            return p, day
    return progress.current_day(cid, today)


def _menu(text, plan, at, time):
    days = plan["days"]
    m = re.search(r"\bday (\d+)", text)
    if m:
        number = int(m.group(1))
        pick = next((i for i, d in enumerate(days) if d["day"] == number), None)
        if pick is None:
            return _out(f"Your plan has {_n(len(days), 'day')}, so there's no day {number}.")
        label = f"Day {number}"
    elif _has(text, "tomorrow"):
        pick, label = (at + 1) % len(days), f"Tomorrow (day {days[(at + 1) % len(days)]['day']})"
    else:
        pick, label = at, f"Today (day {days[at]['day']})"
    meals, slot = days[pick]["meals"], _slot(text)
    if slot:
        found = [x for x in meals if planner.slot_of(x) == slot]
        if not found:
            return _out(f"{label} has no {slot}.", suggest=["What do I eat today?"])
    elif _has(text, "next", "hungry", "right now") and pick == at and re.fullmatch(r"\d\d:\d\d", str(time or "")):
        found = [x for x in meals if (x.get("time") or "") >= time][:1]
        if not found:
            first = days[(at + 1) % len(days)]["meals"][0]
            return _out(f"That was the last meal for today. Tomorrow starts with {first['title']}"
                        + (f" at {first['time']}." if first.get("time") else "."), suggest=["What do I eat tomorrow?"])
    else:
        rows = [f"{x['name']}{' at ' + x['time'] if x.get('time') else ''}: {x['title']} ({_kcal(x)} kcal)" for x in meals]
        return _out(f"{label}:", rows, suggest=["What's my next meal?", "Show me other lunches"])
    x = found[0]
    rows = [f"{it['food']}: {it['household']}" for it in x["items"]]
    also = f" There's also {found[1]['title']}{' at ' + found[1]['time'] if found[1].get('time') else ''}." if len(found) > 1 else ""
    return _out(f"{label}, {x['name'].lower()}{' at ' + x['time'] if x.get('time') else ''}: {x['title']}, {_kcal(x)} kcal.{also}",
                rows, suggest=[f"Show me other {slot or planner.slot_of(x) or 'meal'}s".replace("lunchs", "lunches")])


def _swap(text, plan, at):
    if not plan:
        return _out("You don't have a shared plan yet. I can send your question to your nutritionist.", forward=True)
    slot = _slot(text)
    if not slot:
        here = [s for s in SLOTS if any(planner.slot_of(m) == s for m in plan["days"][at]["meals"])]
        return _out("I can show you other whole meals from your own plan. Which one? "
                    "To change a single food, please ask your nutritionist.", forward=True,
                    suggest=[f"Show me other {'lunche' if s == 'lunch' else s}s" for s in here])
    now = {m["title"] for m in plan["days"][at]["meals"] if planner.slot_of(m) == slot}
    options = {}
    for d in plan["days"]:
        for m in d["meals"]:
            if planner.slot_of(m) == slot and m["title"] not in now:
                options.setdefault(m["title"], f"{m['title']} ({_kcal(m)} kcal), from day {d['day']}")
    if not options:
        return _out(f"Your plan has no other {slot} to offer. Your nutritionist can suggest one.", forward=True)
    return _out(f"These {slot} options are already in your plan, so your nutritionist has approved them for you:",
                options.values(), suggest=[f"What's for {slot} today?"])


def _can_eat(food, client, plan):
    food = re.sub(r"^(?:some|a|an|the|any|more|of)\s+", "", food.strip())
    food = re.sub(r"\s+(?:today|tomorrow|tonight|now|please|on my plan|in my plan|at night)$", "", food)
    hits = planner._mentions(planner._allergen_words((client.get("allergies") or "").split(",")), food)
    if hits:
        return _out(f"Please don't. Your file lists an allergy to {client['allergies']}, and \"{food}\" matches it. "
                    "Ask your nutritionist if you're not sure.", forward=True)
    note = " I can only check the name, not hidden ingredients." if client.get("allergies") else ""
    words = [w for w in re.findall(r"[a-z]+", food) if len(w) > 2 and w not in ("with", "and", "the")]
    where = []
    if plan and words:
        for d in plan["days"]:
            for m in d["meals"]:
                for it in m["items"]:
                    name = f"{it['food']} {it.get('search_term') or ''}".lower()
                    if all(re.search(rf"\b{re.escape(w.rstrip('s'))}", name) for w in words):
                        where.append(f"Day {d['day']}, {m['name'].lower()}: {it['food']}, {it['household']}")
    if where:
        return _out(f"That's already in your plan, in these amounts. Having it at other times or in other amounts is a question "
                    f"for your nutritionist.{note}", list(dict.fromkeys(where))[:5], forward=True)
    facts = _facts(food)
    return _out(f"\"{food[:60]}\" isn't in your plan, so please check with your nutritionist first.{note}"
                + (" Here's what's in it:" if facts and facts["rows"] else ""),
                facts["rows"] if facts else [], forward=True)


def _shopping(text, plan):
    items = [(a["aisle"], i) for a in progress.shopping_list(plan) for i in a["items"]]
    tail = " (cooked weight)"
    for _, i in items:
        key = re.split(r"[ ,(]", i["food"].lower())
        if any(len(w) > 3 and w not in ("white", "cooked", "plain", "fresh", "green", "grilled", "baked", "boiled", "low")
               and re.search(rf"\b{re.escape(w.rstrip('s'))}", text) for w in key):
            match = [f"{x['food']}: {x['grams']} g{tail if x['cooked'] else ''}" for _, x in items
                     if any(len(w) > 3 and re.search(rf"\b{re.escape(w.rstrip('s'))}", text) for w in re.split(r"[ ,(]", x["food"].lower()))]
            return _out(f"For the whole plan ({_n(len(plan['days']), 'day')}) you need:", match)
    rows = [f"{a['aisle']}: " + ", ".join(i["food"] for i in a["items"]) for a in progress.shopping_list(plan)]
    return _out(f"Here's what you need for {_n(len(plan['days']), 'day')}. The Shopping page has the amounts.", rows)


# ======================================================================================
# Nutritionist chatbot: the whole clinic
# ======================================================================================
ADMIN_TIPS = ["Who needs my attention?", "What's on my calendar this week?", "Who hasn't tracked lately?", "High-protein dinners"]


def admin_answer(raw, today: str, context_id=None) -> dict:
    text = _clean(raw)
    clients = db.list_clients()
    names = {w for c in clients for w in re.findall(r"\w+", c["name"].lower())}
    text = _fix(text, names)
    if not (found := _find_clients(text, clients)) and _arabic(text):
        return _out("I only understand questions in English for now, but I can find clients by their Arabic names.", suggest=ADMIN_TIPS)

    if food := _food_question(text):
        if not found:
            return _facts(food) or _out(f"I couldn't find \"{food}\" in the food database. Try a simpler name, like \"2 eggs\".")
    if len(found) > 1:
        return _out("Which client do you mean?", suggest=[f"Tell me about {c['name']}" for c in found[:5]])
    if found:
        return _about(found[0], text, today)

    group = _group(text, clients, today)
    if group:
        return group
    # a misspelled name comes before the open client, so "Kareem's weight" never shows someone else's
    if similar := _find_clients(text, clients, fuzzy=True):
        if len(similar) == 1:
            return _about(similar[0], text, today)
        return _out("Which client do you mean?", suggest=[f"Tell me about {c['name']}" for c in similar[:5]])
    if isinstance(context_id, int) and (c := db.get_client(context_id)):
        if _has(text, "her\\b", "his\\b", "him\\b", "their", "them\\b", "she\\b", "he\\b", "they\\b", "this client", *ABOUT):
            return _about(c, text, today)
    if _has(text, *ABOUT):
        return _out("Which client do you mean? Add their name, or open their page first.",
                    suggest=[f"Tell me about {c['name']}" for c in clients[:4]])
    if _has(text, "thank", "great", "perfect"):
        return _out("You're welcome!", suggest=ADMIN_TIPS[:2])
    hello = _has(text, "hi\\b", "hello", "hey\\b", "help", "what can you", "good (?:morning|evening|afternoon)")
    return _out("Hi! I can look things up in your clients, plans, calendar, messages and meal library. "
                "Use a client's name, or open their page and just ask \"what's their weight?\"" if hello else
                "I didn't understand that. I look things up in your own data, so try one of these, or use a client's name:",
                suggest=ADMIN_TIPS + ([f"Tell me about {clients[0]['name']}"] if clients else []))


ABOUT = ("weigh", "allerg", "medical", "condition", "goal", "target", "calories", "plan\\b", "progress", "track", "streak",
         "ate\\b", "eaten", "eating", "water", "appointment", "phone", "email", "contact", "notes?\\b", "about", "summar",
         "profile", "dislike", "message", "question", "age\\b", "height", "bmi\\b")


def _find_clients(text: str, clients: list[dict], fuzzy=False) -> list[dict]:
    """Clients named in the text: full names first, then first or last names, then small typos."""
    full = [c for c in clients if re.search(rf"(?<!\w){re.escape(c['name'].lower().strip())}(?!\w)", text)]
    if full:
        longest = max(len(c["name"]) for c in full)      # "Rana Haddad" rather than a client called "Rana"
        return [c for c in full if len(c["name"]) == longest]
    words = [re.sub(r"'s$", "", w) for w in re.findall(r"[\w']+", text)]
    stop = {"new", "client", "clients", "test", "the", "will", "may", "can", "walk", "in", "second"}
    parts = {c["id"]: [w for w in re.findall(r"\w+", c["name"].lower()) if len(w) > 1 and w not in stop] for c in clients}
    score = {c["id"]: sum(w in words for w in parts[c["id"]]) for c in clients}
    best = max(score.values(), default=0)
    if best:
        return [c for c in clients if score[c["id"]] == best]
    return _similar_clients(words, clients, parts) if fuzzy else []


# everyday words that must never be taken for a misspelled name
PLAIN = set("what when where which about tell show their them they this that have does with need number phone email give "
            "latest last next plan plans goal note notes today weigh much many client clients please know find from".split())


def _similar_clients(words, clients, parts) -> list[dict]:
    """'Kareem' finds Karim. Only used when nothing else in the question made sense."""
    every = {w for p in parts.values() for w in p if len(w) > 3}
    for w in words:
        if len(w) > 3 and w not in VOCAB and w not in PLAIN and (near := difflib.get_close_matches(w, every, 1, 0.72)):
            return [c for c in clients if near[0] in parts[c["id"]]]
    return []


def _link(cid, tab, label):
    return {"client_id": cid, "tab": tab, "label": label}


def _about(c: dict, text: str, today: str) -> dict:
    cid, name = c["id"], c["name"]
    seen = progress.overview(cid, today)
    plans = db.list_plans(cid)
    shared = next((p for p in plans if p["shared"]), None)

    if _has(text, "appointment", "visit", "calendar", "schedul", "next see"):
        rows = [f"{_day_name(a['date'], today).capitalize()} at {a['time']}, {KIND_TEXT[a['kind']]} ({a['status']})"
                for a in db.list_appointments(today, client_id=cid)]
        return _out(f"{name}'s upcoming appointments:" if rows else f"{name} has no upcoming appointments.", rows,
                    links=[_link(cid, "visits", "Open visits")])
    if _has(text, "weigh", "kilos?\\b", "kg\\b"):
        w = seen["weights"]
        profile = f" Their profile says {c['weight_kg']} kg." if c.get("weight_kg") else ""
        return _out((f"{name}'s latest weight entries:" if w else f"{name} hasn't logged a weight yet.") + profile,
                    [f"{_day_name(x['date'], today).capitalize()}: {x['kg']} kg" for x in w[-5:][::-1]],
                    links=[_link(cid, "progress", "Open progress")])
    if _has(text, "allerg", "dislike"):
        return _out(f"{name}'s allergies: {c.get('allergies') or 'none listed'}. Dislikes: {c.get('dislikes') or 'none listed'}.",
                    links=[_link(cid, "profile", "Open profile")])
    if _has(text, "medical", "condition", "medic", "health", "pregnan"):
        extra = " Marked as pregnant or breastfeeding." if c.get("pregnant_or_breastfeeding") else ""
        return _out(f"{name}'s medical notes: {c.get('medical_notes') or 'none listed'}.{extra}", links=[_link(cid, "profile", "Open profile")])
    if _has(text, "phone", "email", "contact", "call\\b", "number"):
        return _out(f"{name}: phone {c.get('phone') or 'not listed'}, email {c.get('email') or 'not listed'}.",
                    links=[_link(cid, "profile", "Open profile")])
    if _has(text, "private note", "notes?\\b"):
        rows = [f"{_day_name(n['created'][:10], today).capitalize()}: {n['text'][:200]}" for n in db.list_notes(cid)[:5]]
        return _out(f"Your latest private notes about {name}:" if rows else f"You have no private notes about {name}.", rows,
                    links=[_link(cid, "visits", "Open notes")])
    if _has(text, "message", "question", "ask(?:ed)?\\b", "said"):
        msgs = db.list_messages(cid)[-4:]           # looking here doesn't mark them as read
        return _out(f"Latest messages with {name}:" if msgs else f"No messages with {name} yet.",
                    [f"{name if m['sender'] == 'client' else 'You'}: {m['text'][:200]}" for m in msgs],
                    links=[_link(cid, "questions", "Open questions")])
    if _has(text, "target", "calories", "protein", "bmi\\b", "macros", "tdee", "bmr"):
        if shared:
            t = db.get_plan(shared["id"])["targets"]
            return _out(f"{name}'s shared plan targets {round(t['calories'])} kcal, {round(t['protein_g'])} g protein, "
                        f"{round(t['carbs_g'])} g carbs and {round(t['fat_g'])} g fat a day.", links=[_link(cid, "plans", "Open plans")])
        try:
            r = calc.compute(c)
        except calc.ValidationError as e:
            return _out(f"I can't calculate that for {name} yet: {e}.", links=[_link(cid, "profile", "Open profile")])
        t = r["targets"]
        return _out(f"{name} has no shared plan. Calculated from their profile: {round(t['calories'])} kcal and "
                    f"{round(t['protein_g'])} g protein a day. BMI {r['bmi']}, TDEE {r['tdee']} kcal.",
                    links=[_link(cid, "plans", "Open plans")])
    if _has(text, "plan\\b", "plans\\b", "menu", "supposed to eat"):
        plan, at = progress.current_day(cid, today)
        if not plan:
            made = f" You've made {_n(len(plans), 'plan')}, but none is shared." if plans else ""
            return _out(f"{name} has no shared plan.{made}", links=[_link(cid, "plans", "Open plans")])
        d = plan["days"][at]
        return _out(f"{name} is on day {d['day']} of plan #{plan['id']} today:",
                    [f"{m['name']}: {m['title']} ({_kcal(m)} kcal)" for m in d["meals"]], links=[_link(cid, "plans", "Open plans")])
    if _has(text, "water", "glass"):
        return _out(f"{name} has logged {(seen['today'] or {}).get('water', 0)} of {seen['water_goal']} glasses of water today.",
                    links=[_link(cid, "progress", "Open progress")])
    tracked = sum(1 for d in seen["days"] if d["done"])
    t = seen["today"]
    today_text = f"{len(t['meals'])} of {t['total']} meals today" if t and t["total"] else "no meals ticked today"
    if _has(text, "progress", "track", "streak", "ate\\b", "eaten", "eating", "doing", "adher"):
        return _out(f"{name}: {today_text}, {tracked} of the last 14 days tracked, {_n(seen['streak'], 'day')} in a row "
                    f"(best {seen['best_streak']}).", links=[_link(cid, "progress", "Open progress")])
    if _has(text, "goal"):
        return _out(f"{name}'s goal: {GOALS.get(c.get('goal'), 'not set')}.", links=[_link(cid, "profile", "Open profile")])

    upcoming = clinic.next_appointment(cid)
    w = seen["weights"]
    unread = db.unread_counts("client").get(cid, 0)
    rows = [f"Goal: {GOALS.get(c.get('goal'), 'not set')}",
            f"Latest weight: {w[-1]['kg']} kg ({_day_name(w[-1]['date'], today)})" if w else
            f"Weight in profile: {c['weight_kg']} kg" if c.get("weight_kg") else "No weight yet",
            f"Allergies: {c.get('allergies') or 'none listed'}",
            f"Medical notes: {c.get('medical_notes') or 'none listed'}",
            f"Tracking: {today_text}, {tracked} of the last 14 days",
            f"Plan: #{shared['id']} is shared" if shared else "Plan: none shared",
            f"Next appointment: {_day_name(upcoming['date'], today)} at {upcoming['time']}" if upcoming else "No appointment booked"]
    if unread:
        rows.append(_n(unread, "unread question"))
    return _out(f"Here's {name}:", rows, links=[_link(cid, "progress", f"Open {name}")],
                suggest=["What's their plan today?", "Show their weight", "Any private notes?"])


def _group(text: str, clients: list[dict], today: str) -> dict | None:
    t0 = date.fromisoformat(today)

    def people(intro, none, chosen, tab="progress", detail=lambda c: ""):
        if not chosen:
            return _out(none)
        more = f" Showing the first 8 of {len(chosen)}." if len(chosen) > 8 else ""
        return _out(intro + more, [c["name"] + detail(c) for c in chosen[:8]],
                    links=[_link(c["id"], tab, c["name"]) for c in chosen[:8]])

    # "who is allergic to nuts", "clients with diabetes", "vegan clients"
    who = _has(text, "who\\b", "which client", "clients?\\b", "anyone", "anybody", "list")
    m = re.search(r"\ballerg\w*\s+(?:to|of|with)\s+([\w' -]+)", text) or re.search(r"\b([\w']+)\s+allerg", text)
    if m and who:
        wanted = re.sub(r"\b(?:a|an|any|the)\b|\?", "", m.group(1)).strip()
        if wanted not in ("is", "has", "have", "with", "any", "clients", "who", "are", "their", "an"):
            words = set(planner._allergen_words([wanted]))
            hit = [c for c in clients if words & set(planner._allergen_words((c.get("allergies") or "").split(",")))]
            return people(f"Clients whose allergies match \"{wanted}\":", f"No client's file lists an allergy matching \"{wanted}\".",
                          hit, "profile", lambda c: f" ({c['allergies']})")
        return people("Clients with allergies listed:", "No client has an allergy listed.",
                      [c for c in clients if c.get("allergies")], "profile", lambda c: f" ({c['allergies']})")
    if who and (m := re.search(r"\b(diabet|pregnan|hypertens|blood pressure|cholesterol|kidney|thyroid|pcos|vegan|vegetarian)", text)) \
            and not _has(text, "meals?\\b", "recipe", *(s + r"s?\b" for s in SLOTS)):
        key = m.group(1)

        def matches(c):
            notes = " ".join(str(c.get(k) or "") for k in ("medical_notes", "cuisine", "specialist_notes")).lower()
            return key in notes or (key == "pregnan" and bool(c.get("pregnant_or_breastfeeding")))
        word = re.search(rf"{key}\w*", text).group()
        return people(f"Clients whose notes mention \"{word}\":", f"No client's notes mention \"{word}\".",
                      [c for c in clients if matches(c)], "profile")
    if who and (m := re.search(r"\b(lose|gain|maintain)", text)):
        return people(f"Clients who want to {GOALS[m.group(1)]}:", f"No client has the goal to {GOALS[m.group(1)]}.",
                      [c for c in clients if c.get("goal") == m.group(1)], "profile")

    if _has(text, "appointment", "calendar", "schedul", "agenda", "visits?\\b", "booked", "free time", "busy"):
        if _has(text, "tomorrow"):
            first = last = t0 + timedelta(days=1)
            label = "tomorrow"
        elif _has(text, "today", "tonight"):
            first = last = t0
            label = "today"
        else:
            first, last, label = t0, t0 + timedelta(days=6), "in the next 7 days"
        items = [a for a in db.list_appointments(first.isoformat(), last.isoformat()) if a["status"] == "planned"]
        return _out(f"You have {_n(len(items), 'appointment')} {label}" + (":" if items else "."),
                    [f"{_day_name(a['date'], today).capitalize()} at {a['time']}: {a['client_name']}, {KIND_TEXT[a['kind']]}" for a in items[:12]],
                    links=[{"view": "calendar", "label": "Open calendar"}])

    if _has(text, "high[- ]protein", "low[- ]cal", "light", "librar", "recipe", "meals?\\b", "vegan", "vegetarian",
            *(s + r"(?:e?s)?\b" for s in SLOTS)) and not _has(text, "tick", "track", "ate\\b", "skipp"):
        return _library(text)

    if _has(text, "unread", "unanswered", "new (?:question|message)", "questions?\\b", "messages?\\b", "inbox"):
        waiting = [r for r in clinic.inbox() if r["unread"]]
        return _out(f"{_n(len(waiting), 'client')} {'has' if len(waiting) == 1 else 'have'} unread questions:" if waiting
                    else "No unread questions. You're all caught up.",
                    [f"{r['name']}: {r['text']}" if r["sender"] == "client" else r["name"] for r in waiting[:8]],
                    links=[_link(r["id"], "questions", r["name"]) for r in waiting[:8]])

    if _has(text, "attention", "urgent", "to do\\b", "todo", "needs? me", "priorit", "what should i do", "waiting"):
        todo = progress.dashboard(today)["attention"]
        tab = {"question": "questions", "new": "profile", "plan": "plans", "idle": "progress"}
        return _out(f"{_n(len(todo), 'client')} could use your attention:" if todo else "Nothing is waiting for you.",
                    [f"{a['name']}: {a['reason']}" for a in todo[:8]],
                    links=[_link(a["id"], tab[a["kind"]], a["name"]) for a in todo[:8]])

    if _has(text, "inactive", "quiet", "hasn't", "hasnt", "haven't", "havent", "not track", "stopped", "isn't track", "lately", "disappear"):
        rows = [r for r in clinic.table(today) if r["login"] and r["shared"] and (r["quiet_days"] is None or r["quiet_days"] >= 3)]
        rows.sort(key=lambda r: -(r["quiet_days"] if r["quiet_days"] is not None else 9999))
        return people("These clients have a shared plan but nothing tracked for 3 days or more:",
                      "Every client with a login and a shared plan has tracked something in the last 3 days.", rows, "progress",
                      lambda r: f": {'never tracked' if r['quiet_days'] is None else _n(r['quiet_days'], 'day') + ' ago'}")

    if _has(text, "most active", "best", "top\\b", "streak", "doing well", "consistent"):
        rows = sorted((r for r in clinic.table(today) if r["tracked"]), key=lambda r: (-r["tracked"], -r["streak"]))
        return people("The most consistent trackers over the last 14 days:", "Nobody has tracked anything in the last 14 days.", rows,
                      "progress", lambda r: f": {r['tracked']} of 14 days, {_n(r['streak'], 'day')} in a row")

    if _has(text, "without (?:a )?(?:shared )?plan", "no (?:shared )?plan", "need(?:s)? a plan", "don't have a plan"):
        return people("These clients have no shared plan:", "Every client has a shared plan.",
                      [c for c in clients if not any(p["shared"] for p in db.list_plans(c["id"]))], "plans")
    if _has(text, "sign(?:ed)?[- ]?ups?", "new clients?"):
        return people("New sign-ups whose profile needs filling in:", "There are no new sign-ups waiting.",
                      [c for c in clients if c.get("new_signup")], "profile")
    if _has(text, "how many client", "number of client", "all (?:my )?clients", "list (?:of )?(?:my )?clients", "my clients", "who are my"):
        return people(f"You have {_n(len(clients), 'client')}:", "You have no clients yet.", clients)
    return None


def _library(text: str) -> dict:
    meals, slot = db.list_meals(), _slot(text)
    found = planner._lookup_all({it["search_term"].strip().lower() for m in meals for it in m.get("items", [])})
    rows = []
    for m in meals:
        words = " ".join([m["name"]] + [f"{i['food']} {i['search_term']}" for i in m["items"]]).lower()
        n = planner._sum(planner.scale((found.get(i["search_term"].strip().lower()) or {}).get("per_100g"), i["grams"]) for i in m["items"])
        rows.append((m, words, n["calories"], n["protein_g"]))
    label = []
    if slot:
        rows = [r for r in rows if slot in r[0]["slots"]]
    for tag in ("vegan", "vegetarian"):
        if _has(text, tag):
            rows = [r for r in rows if tag in r[0]["tags"] or (tag == "vegetarian" and "vegan" in r[0]["tags"])]
            label.append(tag)
            break
    for word, wanted in (("without", False), ("with", True)):
        if m := re.search(rf"\b{word}\s+([a-z]+)", text):
            food = m.group(1)
            if food in ("high", "low", "more", "less", "the", "a", "my"):
                continue
            # "without dairy" covers milk, cheese, yogurt...
            words = planner.ALLERGEN_KEYWORDS.get(food.rstrip("s")) or [food.rstrip("s")]
            rows = [r for r in rows if bool(planner._mentions(words, r[1])) == wanted]
            label.append(f"{word} {food}")
            break
    if _has(text, "high[- ]protein", "more protein", "most protein", "protein"):
        rows.sort(key=lambda r: -(r[3] * 4 / r[2] if r[2] else 0))
        label.insert(0, "highest share of protein first")
    elif _has(text, "low[- ]cal", "light"):
        rows.sort(key=lambda r: r[2])
        label.insert(0, "lowest calories first")
    what = {"lunch": "lunches", None: "meals"}.get(slot, f"{slot}s")
    detail = f" ({', '.join(label)})" if label else ""
    if not rows:
        return _out(f"No {what} in your library match that{detail}.", links=[{"url": "/library", "label": "Open meal library"}])
    more = f" Showing {min(8, len(rows))} of them:" if len(rows) > 8 else ""
    return _out(f"{_n(len(rows), 'match').replace('matchs', 'matches')} for {what}{detail}. Numbers are for one normal portion.{more}",
                [f"{m['name']}: {round(k)} kcal, {round(p)} g protein" for m, _, k, p in rows[:8]],
                links=[{"url": "/library", "label": "Open meal library"}])
