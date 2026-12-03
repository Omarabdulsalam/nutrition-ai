# NutriAI: diet planner for nutrition specialists

NutriAI is a Flask + SQLite web app for a nutritionist and their clients. It uses **no paid AI service**.
The nutritionist enters a client's profile, the app calculates their targets, and it builds a multi-day plan
from the clinic's own **meal library**. Every food's nutrients come from **USDA FoodData Central**.
Clients log in to a portal of their own.

## Features

**Nutritionist (admin)**
- **Client records:** body stats, goal, activity, allergies, dislikes, medical notes, cuisine and budget,
  plus a sortable and filterable client table with CSV export
- **Assessment** (`calc.py`): BMI, BMR (Mifflin-St Jeor or Katch-McArdle), TDEE, calorie and macro targets,
  fiber and water targets, and safety warnings (under-18s, pregnancy, low BMI, low carbs)
- **Plan generation** (`planner.py`): 1 to 7 days and 3 to 6 meals a day, in English, Arabic or French
  - Built from the meal library, with portions balanced to the calorie target
  - Allergies, dislikes, medical notes and diet rules are applied to whole plans and single-meal swaps
- **Plan editor:** edit grams, swap a meal, copy a day, add foods from USDA and edit the tips,
  then share the plan with the client
- **Meal library** (`/library`): add and edit the meals the planner uses (36 starter meals are included)
- **Booklet / PDF:** an illustrated A4 booklet for each plan, with a cover in a choice of colours,
  a personal message, day pages, a shopping list and a tracker. It is saved through the browser's
  "Save as PDF", and Arabic booklets are laid out right to left.
- **Calendar:** weekly appointments with a double-booking warning
- **Messages:** an inbox of client questions, saved replies and group messages
- **Client page extras:** private notes, weigh-ins, and Call and WhatsApp buttons
- **Assistant:** a rule-based chatbot that answers questions from the app's own data (not generative AI)
- **Backup:** one-click download of all data from Settings
- Quick meal analyzer at `/quick`

**Client portal** (`/me`)
- Their own shared plans, booklet and shopping list
- Progress tracking: meals ticked off, water, weight, streaks and badges
- Next appointment, messages to the nutritionist, and a chatbot for questions about their plan

**Logins**
- The admin first logs in with `APP_USER` / `APP_PASSWORD`, then can choose their own username and password
  in **Settings → Your login**. Those are stored hashed in the database and replace the `.env` login.
  Forgot them? Change `APP_PASSWORD` (in `.env` or on your host) and restart: the `.env` login works again.
- Clients log in with their email or phone and a password. They can sign up on the login page,
  or the nutritionist can create their account. Set `ALLOW_SIGNUP=0` to allow only the second.
- A login is locked for 15 minutes after 10 wrong passwords. Clients only ever see their own data.

## Run it locally
```bash
python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env           # macOS/Linux: cp .env.example .env
```
Then edit `.env` and set at least `APP_PASSWORD`, `SECRET_KEY` and `USDA_API_KEY`
(the USDA key is free from https://fdc.nal.usda.gov/api-key-signup). Then start the app:
```bash
python app.py                    # open http://localhost:5000
```
Every setting is explained in [.env.example](.env.example).

## Deploy on Render
1. Create a **Web Service** from this GitHub repo, using a **paid instance**. The free tier has no
   persistent disk, so all data would be lost on every restart.
2. **Build command:**
   ```
   pip install -r requirements.txt
   ```
3. **Start command:**
   ```
   gunicorn app:app -w 1 --threads 4 --timeout 120 -b 0.0.0.0:$PORT
   ```
   Keep one worker (`-w 1`), because SQLite works best with a single process.
4. Add a **persistent disk** of 1 GB mounted at `/var/data`.
5. Set these **environment variables**:

   | Variable | Value |
   |---|---|
   | `USDA_API_KEY` | your free USDA key |
   | `APP_USER` | the admin login name |
   | `APP_PASSWORD` | a strong admin password |
   | `SECRET_KEY` | a long random string (see below) |
   | `COOKIE_SECURE` | `1` |
   | `APP_DB` | `/var/data/nutriai.db` |
   | `CACHE_DB` | `/var/data/cache.db` |
   | `ALLOW_SIGNUP` | `1` to let clients sign up, `0` to create every account yourself |

   Do **not** set `FLASK_DEBUG` on the server.

   Generate `SECRET_KEY` with:
   ```
   python -c "import secrets;print(secrets.token_hex(32))"
   ```
   If you change it later, everyone is logged out.
6. Deploy, open the site, log in as the admin, and set the clinic name and contact in **Settings**.

**Backups:** download a backup **every week** from **Settings → Backup** and keep it somewhere private.
It contains client health data and client password hashes (the admin login is left out). The app has no restore button.

## Disclaimer
This tool drafts plans for a qualified specialist to review. It is not a substitute for professional judgement,
especially for medical conditions, pregnancy, children or eating disorders. The chatbot is keyword-based
and does not give medical advice.
