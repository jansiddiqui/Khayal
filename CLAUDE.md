# Khayal (خیال) — Build Spec for Claude Code

Khayal means both "thought" and "care" in Urdu.

AI-Based Cognitive Gaming and Memory Assistance Platform for Elderly Dementia Patients
CSE471 Deep Learning — Satyam Kumar, Jan Mohammad

This file is the source of truth. Build in the milestone order below. After each milestone: run the app, run the tests, commit, and stop for review. Do not start the next milestone unless asked.

---

## 0. Safety rules (never break)
1. Never delete, move or overwrite anything outside this repository folder (home folder, AppData, Python/Node installs, .gitconfig, system folders).
2. No recursive deletes with variables or globs (rm -rf $X, rm -rf *, Remove-Item -Recurse, find -delete, del /s). Delete only explicit, literal paths inside the repo; print the absolute path first and confirm it is inside the repo.
3. Check the working directory before any command that writes or deletes.
4. Ask me before deleting more than one file, touching anything outside the repo, or installing/uninstalling software.
5. Back up data/khayal.db to data/backups/ before migrations, seed resets or data cleanup.
6. Push to GitHub after every milestone.
7. If something outside the repo looks broken (Python, Node, git config), stop and report it; never repair it yourself.

## 1. What we are building (prototype scope)

A web app with two roles:

- **Patient**: plays adaptive brain games, sees reminders, uses "Who is this?" to identify family photos, and does a weekly voice task.
- **Caregiver** (also used by the doctor): links to a patient, sets reminders, uploads family photos, and sees score trends, decline alerts and session history.

The AI modules have **stable interfaces now and simple placeholder logic**. The real trained models will be dropped in later without changing the API.

| Module | Prototype behaviour (now) | Later (real model) |
|---|---|---|
| Adaptive difficulty | **Real**, rule-based (section 6) | Contextual bandit / DQN |
| Decline tracking | **Real**, rolling-baseline z-score (section 6) | LSTM/GRU |
| Speech screening | Records and stores audio; returns placeholder score + `"model": "stub"` | Whisper + fine-tuned BERT |
| Face recognition | **Real, on the phone** (section 13): caregiver tags photos; the elder can also use the camera (YuNet + SFace in the browser, open-set, never a wrong name) | Larger or fine-tuned embedding models |
| Emotion detection | Off by default; interface only | CNN on FER-2013 |

Out of scope for the prototype: mobile app, MRI, real push notifications (use in-app notifications), deployment.

## 2. Tech stack (decided, do not change without asking)

- **Frontend:** React 18 + Vite + TypeScript, Tailwind CSS, React Router v7 (`react-router` package, library mode), TanStack Query, Recharts for charts, Axios, lucide-react for icons, `motion` for animation (approved, section 11).
- **Backend:** Python 3.11+ (3.12 is fine), FastAPI, SQLAlchemy 2.0 + Alembic migrations, Pydantic v2, Pillow (photo resizing), SQLite for now (one config line to switch to PostgreSQL), JWT auth (passlib + python-jose, with `bcrypt==4.0.1` pinned because passlib 1.7.4 breaks on newer bcrypt), Uvicorn.
- **ML:** plain Python modules in `ml/` that the backend imports through `backend/app/services/`. NumPy/pandas only in anything the backend imports. **PyTorch (approved, CPU)** is for research code only (`ml/dl/` deep-learning decline detection, `ml/adaptive/neural.py`): it lives in `ml/requirements-dl.txt` / `ml/requirements-bandit.txt` and its own environment `ml/.venv`, never in the backend, until a model is wired into the app.
- **Tests:** pytest + httpx (FastAPI TestClient) for backend + ml; Vitest + React Testing Library + jsdom + `@testing-library/jest-dom` for frontend.
- **Package managers:** npm for frontend, `uv` or `pip` + `requirements.txt` for backend.
- **Hosting (public demo, decided):** Voroa free tier, PostgreSQL through `psycopg[binary]` (approved), files in a database table (`KHAYAL_STORAGE=db`), `KHAYAL_DEMO_MODE=1`. Steps: `docs/DEPLOY-VOROA.md`. The demo banner is on every screen except game boards in play mode, which must still fit 375 × 812 without scrolling (decided). Banner text: "Demo only: no real health info or photos.", 20px everywhere, at most 2 lines at 375px.

## 3. Repo structure

```
khayal/
├── CLAUDE.md
├── README.md                 # how to run everything
├── frontend/                 # React app (both roles)
│   └── src/
│       ├── pages/patient/    # Home, Games, Reminders, WhoIsThis (+ Memories), VoiceTask
│       ├── pages/caregiver/  # Dashboard, PatientDetail, Reminders, FamilyPhotos
│       ├── games/            # one folder per game
│       ├── components/       # BigButton, Card, Layout, etc.
│       └── api/              # typed API client
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── models.py         # SQLAlchemy models
│   │   ├── schemas.py        # Pydantic schemas
│   │   ├── routes/           # auth, patients, sessions, reminders, family, speech, alerts
│   │   └── services/         # adaptive.py, decline.py, speech.py, face.py (call into ml/)
│   ├── tests/
│   └── requirements.txt
├── ml/
│   ├── adaptive/rule_based.py
│   ├── adaptive/bandit.py    # research bandits (Round 2 batch 1); neural.py needs ml/.venv
│   ├── decline/zscore.py
│   ├── decline/simulator.py  # synthetic patient generator
│   ├── speech/stub.py
│   └── notebooks/            # Jan's experiments for the paper
└── data/                     # sqlite db, uploads (gitignored)
```

## 4. Accessibility rules for the patient UI (mandatory)

Our users are elderly people with memory problems. Every patient screen must follow these rules:

- Base font **≥ 20px**, headings ≥ 32px. Buttons **≥ 64px tall**, full-width on mobile.
- High contrast (WCAG AA minimum), no text on images, no grey-on-grey.
- **One main action per screen.** At most 3 buttons visible.
- No time pressure by default. Games never show a countdown unless the game is about reaction time.
- No negative words. Use "Let's try another" instead of "Wrong!". Always end a session on encouragement.
- Simple icons + words together, never icons alone.
- Every screen has a big "Home" button in the same place.
- Optional text-to-speech (browser `speechSynthesis`) for instructions, toggled from Home.

**Patient Home layout (decided):**

- Top bar: the big "Home" button, next to it a "Read aloud: On/Off" toggle (icon + words), and a "More" button ("Settings" on wider screens) that opens a settings sheet with vibration (default on) and soft sound (default off) (decided in Phase C). The top bar is the same on every patient screen and does not count toward the 3-button limit.
- Below it: a "Next reminder" info card (information only, not a button).
- Then exactly 3 big buttons: "Play a game", "Today's reminders", "Who is this?".
- The weekly voice task is not on Home. It appears inside the games list as "Tell me about a picture", and only when it is due.

**Patient UI decisions (decided after the UI audit, `docs/ui-audit.md`):**

- Game pieces (cards, tiles, answer options, word choices) never count toward the 3-button rule. The rule covers navigation and actions.
- **Quiet links (accepted after Round 2 batch 3):** a secondary sheet (e.g. the Settings sheet) or a secondary screen (e.g. "More games", with "See other games") may have one quiet text link below its main controls, such as "Tell us something". It does not count toward the 3-button rule; main screens (Home, today's games, a game) never get one.
- No important button below the fold at 375 × 812: every game board, every answer and every commit button ("Done", "Create account") is visible without scrolling. Game screens use a compact play mode for this.
- **Games fit 375 × 667 too (decided, branch `fit-667`)**, in English, Hindi and Urdu, without going under the section 4 minimums (text ≥ 20px, buttons ≥ 64px; game pieces keep their sizes). Layout changes, not smaller text:
  - boards fill the space left (size containers): Set the clock (clock beside the hand choices / answers, never under 10rem), Where did it go? (boxes 3.2–5.2rem), Tap the squares (squares 64px–7rem), Tap When Green (circle 12–16rem);
  - Join in order: 5 columns from 17 marks; the random offset of each mark shrinks as the board fills (16% of a cell up to 9 marks, 8% up to 16, none above); the board's minimum height leaves room for it, so marks never touch (tested);
  - Find the Pairs: on short phones 18–20 cards take 5 columns of 4 rows (cards about 60px wide, pictures only) instead of 4 columns of 5 rows, which ran under "hide the cards";
  - Remember the Words' pick list: on short phones (under 700px tall, the `short-phone` variant) 12 words take 3 columns of 4 rows at 20px (in 2 columns their 6 rows ran under "Show me again" and Done);
  - counts ("3 of 7", "0 of 16 joined") follow the instruction on its last line when there is room; tighter gaps; long two-item answers in Market day level 10 use the narrow answer style.
  - **The one exception:** Market day level 8 (pay for two items, 7 notes and coins) needs a third purse row at 667px. Pay is sticky at the bottom there (on every Pay screen, so it never goes below the fold); the last purse row scrolls into view above it.
  - Measured per game, level and step with a temporary page (`/__fit`, removed before merging): every first screen at levels 1–10 and every later step at levels 1, 5 and 10, checking that nothing scrolls, nothing important is below the screen and no button is covered by another. Screenshots: `docs/games/fit-667/`.
- No hidden timers (see section 7). Reaction Tap is the only game that measures speed.
- **Patient sign-in = device pairing.** The caregiver patient page shows a 6-digit pairing code, valid for 10 minutes. The patient's device enters it once and stays signed in for 90 days. Caregivers keep email + password login.
- **Pairing is easy to find and fast (decided, branch `pair-entry`):**
  - The landing page header has a "Pair a phone" button at every width (also in the phone menu), and the hero has an outlined "I have a code" next to "Request an invite" ("See how it works" moved to the small links below).
  - With the code, the caregiver's pairing panel shows a QR code and a link `/pair?code=123456&lang=hi` (the elder's app language; none for English), with "Copy link" and, on phones, "Send on WhatsApp" (a `wa.me` link with the message ready).
  - The link (or a scanned QR code) opens the pairing page with the code filled in and one big Start. If the code has run out or was used, the usual kind message and the code box come back.
  - The code is the same one-time code: valid 10 minutes, one use, the same rate limits. No server change.
  - The pairing page is now in Hindi and Urdu when opened from a link with `?lang=` (only on a device nobody is signed in on); otherwise English as before.
  - QR codes come from `qrcode-generator` (MIT, no dependencies; approved), drawn as one SVG path in `components/caregiver/QrCode.tsx`.
- **Fonts (approved dependencies):** `@fontsource/atkinson-hyperlegible` on the patient side, `@fontsource/inter` on the caregiver side.
- **Patient game names:** "Find the Pairs" (Memory Match), "Follow the Colours" (Sequence Recall), "Remember the Words" (Word Recall), "About Today" (Daily Orientation), "Tap When Green" (Reaction Tap). Caregiver screens keep the clinical names.
- Demo family photos are plain coloured silhouettes in palette colours (teal, saffron, deep brown), with no names or initials, so they never give away an answer.
- **No emoji anywhere in the UI**, patient or caregiver. Interface icons (Home, Read aloud, reminders, games, status, alerts) come from `lucide-react` (approved dependency) in one consistent stroke style, always next to words. Memory Match cards use 10 flat SVG illustrations in one style (chai, roti, mango, rickshaw, marigold, cricket bat, diya, kite, elephant, coconut) as React components in `frontend/src/games/memory/art/`: clear shapes, few details, high contrast, recognisable at 60px. Plain text marks such as ✓ and ● stay only where they carry meaning; `copy.ts` has no decorative symbols.

The caregiver UI can be a normal dense dashboard.

## 5. Data model

- **User**: id, name, email, password_hash, role (`patient` | `caregiver`), created_at; patients also: city, pinned_games, voice_task_enabled (default false), voice_consent_at (nullable), core_games (nullable = default core set, section 7), festivals (nullable = festival question off), language (`en` | `hi` | `ur`, Round 2 batch 5), voice_check (JSON, what read-aloud found on the elder's device)
- **CareLink**: caregiver_id, patient_id (one caregiver can have many patients)
- **GameSession**: id, patient_id, game_type, level_start, level_end, started_at, ended_at, rounds_played, rounds_correct, avg_reaction_ms, hints_used, emotion_summary (nullable JSON)
- **GameRound**: id, session_id, level, correct (bool), reaction_ms, hint_used (bool), study_ms (nullable, see section 7), errors (nullable int, games v2 D1: wrong placements/taps, clock error bits, delayed-recall false alarms; not in the composite)
- **PlayerLevel**: patient_id, game_type, current_level (1–10), updated_at
- **TutorialState**: patient_id, game_type, seen_at (nullable: a caregiver asked to show it again)
- **Reminder**: id, patient_id, title, type (`medicine` | `meal` | `appointment` | `other`), time_of_day, repeat (`once` | `daily` | `weekly_days`), on_date (once), start_date + optional end_date (daily / weekly_days), days_of_week (weekly_days), active. Dates are days on the app clock; a reminder whose day or end date has passed is listed under "Past reminders" (kept with its history).
- **ReminderLog**: reminder_id, date, status (`done` | `missed`)
- **FamilyMember**: id, patient_id, name, relation, photo_paths (JSON list), note
- **SpeechSample**: id, patient_id, audio_path, content_type, recorded_at, duration_ms, transcript (nullable), risk_score (nullable), model_version
- **Feedback** (Round 2 batch 3): id, user_id, role, kind (`hard` | `liked` | `other`), text, page, audio_key/audio_type (voice note, nullable), status (`new` | `read` | `resolved`), created_at, updated_at
- **User** (more-games-rotation): hidden_games (JSON, games outside the core set hidden from More games), more_games_state (JSON, today's 3 and the offer history)
- **AdminLog** (Round 2 batch 3): id, admin_id (nullable), admin_email, at, action, detail; **SystemState**: key, value, updated_at
- **PatientEvent** (Round 2 batch 2): id, patient_id, actor_id (nullable), at, kind (`settings` | `reminder` | `family`), summary. Settings changes for the caregiver timeline.
- **MoodCheckin** (Round 2 batch 4): id, patient_id, date (unique per patient), mood (`good` | `okay` | `not_so_good`, null = skipped), answered_at
- **FaceEmbedding** (face-recognition): id, patient_id, member_id, photo (family photo file name), model (`sface-fp32-2021dec+yunet-2023mar` since face-fp32; rows from another model are never compared), vector (float32 bytes, unit length), quality (JSON), created_at; **User.face_enabled** (separate opt-in, migration 0018)
- **MemoryEntry** (Round 2 batch 4): id, patient_id, title, story, photo_paths (JSON, 1–5 shown to the elder), voice_path/voice_type/voice_ms (nullable), created_by, created_at, updated_at
- **Alert**: id, patient_id, type (`decline` | `missed_reminders` | `speech_risk`), message, severity (`info` | `warning` | `critical`), created_at, acknowledged

## 6. Core logic (implement exactly)

### Adaptive difficulty (`ml/adaptive/rule_based.py`)
- Levels 1–10 per game per patient. Start at level 2.
- After every **5 rounds**, compute the success rate `s` over those rounds.
- `s ≥ 0.85` → level +1. `s < 0.55` → level −1. Otherwise stay. Clamp to 1–10.
- Target zone is 60–80% success. Store every change.
- Interface: `next_level(current_level: int, recent_rounds: list[Round]) -> int`. Keep this signature; the RL version will implement the same one.

### Decline tracking (`ml/decline/zscore.py`)
- Per patient per game, use the **composite score** = accuracy × level / 10, adjusted for reaction time (document the formula in code).
- Baseline = mean and std of the patient's first 10 sessions (or all sessions if fewer than 10, with no alerts raised until there are 10).
- For each new session, take the rolling mean of the last 5 sessions. `z = (rolling_mean − baseline_mean) / baseline_std`.
- `z < −1.5` → `warning` alert. `z < −2.5` → `critical` alert. Do not raise the same alert type more than once per 7 days.
- Interface: `assess(sessions: list[SessionSummary]) -> DeclineResult(score, z, status, explanation)`.

**v2 changes (decided; these override the baseline and alert bullets above):**

- **Warm-up:** ignore each game's first 5 completed sessions. The baseline = the next 10 completed sessions (sessions 6–15). No z and no alerts for a game until it has 15 completed sessions; until then the chart shows "Learning this patient's normal (8/15 sessions)".
- **Std floor:** baseline std = max(sample std, 0.05, 0.15 × baseline mean).
- **Clipping:** clip z to [−4, 4] before alerts and before the overall index, so one game can't dominate. The unclipped z is kept for reference.
- **Escalation:** a `critical` alert may be raised within 7 days of a `warning` for the same patient. The same severity stays limited to once per 7 days.
- The first version (floor 0.02, no clipping, no warm-up, no escalation) is kept as `zscore.LEGACY` for the ablation in `python -m ml.decline.evaluate`.
- **Alert rule B is the default (decided after the evaluation):** a decline alert is raised only when the same game's z is below −1.5 on its last 3 completed sessions in a row; the severity comes from that game's latest z (critical below −2.5). Rules A–E stay selectable for the evaluation and per install via `KHAYAL_ALERT_RULE` (`any` = A, `persistence` = B, `two_games` = C, `index` = D, `persistence_or_index` = E). Results: `ml/results/decline_eval.md`.

**Composite score (decided, used in the paper).** Per *completed* session; stopped-early sessions are excluded.

- `acc` = (correct rounds without hint + 0.5 × correct rounds with hint) / rounds
- `lvl` = level_start / 10 (About Today: `lvl` = 1)
- `rt` = clamp(patient's baseline median reaction time for this game / this session's median reaction time, 0.5, 1.5). The baseline is the median over the baseline sessions (6–15, after the warm-up); until those exist, `rt` = 1. About Today: `rt` = 1.
- `composite = acc × lvl × rt`

**Overall cognitive index** = mean of the latest z across the games that have a baseline. The caregiver patient list shows it as a status dot (Stable / Watch / Declining).

**One status scale on caregiver screens (decided):** each game and the overall index use the same words and thresholds (Stable at −0.5 or above, Watch below −0.5, Declining below −1.5, Learning before a baseline), labelled "This game: …" and "Overall: …", with a one-line explanation when they differ. Alerts keep their own thresholds (warning below −1.5, critical below −2.5). Each alert line about a game links to that game's chart and highlights it for 2 seconds. **Patient page (caregiver-polish):** summary first; repeated alerts are grouped into one card with a count (decline alerts by game), with "Acknowledge all"; the overall-trend and games sections open only when something is on Watch or Declining, and only Declining game charts open by themselves; the other sections start closed with their status in the heading.

**Theme (decided):** all colours and fonts come from `frontend/src/theme.css`. Light mode only. One calm primary (deep indigo), one warm accent (marigold); warm paper + Atkinson Hyperlegible on the patient side, near-white + Inter on the caregiver side.

**Secondary signals** (shown on the dashboard, no alerts yet): stopped-early rate and hint rate over the last 14 days, and reminder adherence (patient-marked only).

**Delayed Word Recall scores (checked in more-games-rotation):** the scoring is right. After a level-2 Remember the Words session, a perfect delayed check scores 0.2 and half right scores 0.1 (composite = accuracy × level / 10); a perfect check at level 4 scores 0.4. Low values at low levels are real results. The charts used to start the y-axis at 0–1 for every game, which squashed them near 0; the axis now fits the scores.

**Score charts (decided):** the x-axis is the session number, dated at each day's first session (at most 6 dates), so several sessions on one day never repeat a date. The tooltip says "Session 12 · 9 Nov 2026, 4:30 pm".

Each decline alert carries a plain explanation, e.g. "Memory Match average dropped from 0.62 to 0.41 over the last 5 sessions (z = −2.7)."

### Synthetic data (`ml/decline/simulator.py`)
- Generate patients with profiles `healthy` (flat), `mci` (slow decline), `moderate` (faster decline + more variance) over 90 days.
- Provide a CLI `python -m ml.decline.simulator --patients 30 --days 90 --out data/sim.csv` and a seed script that loads 3 demo patients into the DB.
- This data is also used later for training the LSTM, so keep the column names stable.
- Rounds are generated and passed through the real adaptive engine (`next_level`), not made-up final scores.
- Stable CSV columns: `patient_id, profile, day, game_type, level_start, level_end, rounds, correct, hints, median_rt_ms, completed, composite`.
- Study time (`study_ms`) is simulated only when `simulate_patient` gets a second generator (`study_rng`); it is not in the CSV, and without it every other number stays the same. Used by the deep-learning experiments (`ml/dl/`), which simulate the pre-games-v2 set (`core=LEGACY_CORE, delayed=False`, exactly the simulator their reported results came from).
- `python -m app.seed --demo-history` loads 90 days for the 3 demo patients, one per profile.

### Speech (`ml/speech/stub.py`)
- `score(audio_path) -> SpeechResult(transcript=None, risk_score=None, model_version="stub-0")`.
- The backend stores the audio and shows "Analysis coming soon" in the UI. Do not fake a number.

### Missed reminders
- Raise a `warning` alert if 3 or more reminders were missed in the last 48 hours.

### Overdue reminders: ask, don't urge (decided in Phase C)
- A reminder says "It's time for this" only during its **on-time window**: 1 hour after its time, or, for medicine, the caregiver's **safe late window** if one is set (default: none, so the standard hour). Never "Now" after that window.
- After the window, the patient is asked "This was for 9:00 AM. Is it done?" with two answers:
  - **"Yes, it's done"**: recorded as done and **confirmed later** (`ReminderLog.late`, with `logged_at` as the time it was confirmed). Adherence counts it; the caregiver page shows it as "confirmed later".
  - **"No / not sure"**: never says to take it. The patient sees "Please ask your family before taking it." The caregiver immediately gets a notice ("Kamala wasn't sure about the 9:00 AM reminder …"; alert type `reminder_unsure`, `warning` for medicine, `info` otherwise), without waiting for the 3-missed rule. One notice per reminder per day. A later "Yes, it's done" still counts, as confirmed later.
- If the same medicine (same title, type medicine) has another dose later today, the earlier dose is no longer shown on the patient's screens once the later dose's time has come. The caregiver keeps its record.
- Home's "Next reminder" shows a reminder in its on-time window, else the next upcoming one; never an overdue one as "Now".
- Missed logging waits for 2 hours or the safe late window, whichever is longer. Patient wording never suggests a dose; this is not medical advice.

## 7. Games (frontend `src/games/`)

Each game is a self-contained component: it receives `level`, reports each round as `{correct, reaction_ms, hint_used}`, and shows a calm end screen.

1. **Memory Match**: flip cards to find pairs. Level controls the number of pairs (2 → 10) and the preview time.
2. **Sequence Recall**: coloured tiles light up; the patient repeats the order. Level controls the sequence length (2 → 7).
3. **Word Recall**: show 3–8 everyday words, a short distraction, then pick the ones seen from a list.
4. **Daily Orientation**: day, date, season, and "Which of these is your grandson?" using family photos. No difficulty levels; results go to the trend only.
5. **Reaction Tap**: tap when the circle turns green. The only game with timing.

Games v2 (`docs/games/research.md`; all levelled 1–10, 5 rounds, the same adaptive rule and composite; `errors` stored but not scored):

6. **Join in order** (`colour_trails`, caregiver name "Colour Trails"; Trail Making / Color Trails idea): tap numbered marks in order; a line joins each right tap; a tap that doesn't join says "Let's look for 4". Levels 1–4: Part 1 with 5/7/9/12 numbers; 5–10: Part 2 with 6→16 numbers alternating teal circle and saffron square (shape and colour), half of the numbers also shown in the other colour to be left alone. Right = finished with at most 1 wrong tap. `reaction_ms` = median gap between joins, recorded silently (D2). `errors` = taps that didn't join.
7. **Set the clock** (`clock_setting`, "Clock Setting"; Clock Setting / Reading idea, no free drawing): "Set the clock to 10 past 11" (words and digits); tap where the short hand goes, then the long hand; either can be moved again (tap, or the arrow keys) before Done. Levels: 1 read o'clock (3 choices) · 2 set o'clock · 3 half past · 4 quarter past/to · 5 five-minute steps · 6 "10 past 11" pull · 7 face with only 12/3/6/9 · 8 ticks only · 9 words only ("twenty to four") · 10 "what will the time be in an hour and a half?" (3 choices). Right = short hand in the right hour sector (on the hour at o'clock) and long hand within 5 minutes. `errors` bits: 1 = short hand, 2 = long hand.
8. **Market day** (`money_handling`, "Money Handling"; IADL finances / financial-capacity idea): pay at a shop by tapping notes and coins onto the counter (tap again to take back), then Pay; later levels ask about change or a budget with 3 choices. Levels: 1 one note (₹10/20/50 in the purse) · 2 two equal notes · 3 two different notes · 4 notes + a coin · 5 three or four pieces · 6 pay for the cheaper of two items · 7 change from a round note · 8 pay for two items · 9 change in coins · 10 "You have ₹100. Which two can you buy?". Right = the exact amount (no overpaying) or the right choice. Money is simplified ₹ tokens in each note's colour family with a large value, no portraits or security features (D5); prices in `frontend/src/games/moneyHandling/prices.ts`. The running total is not shown: counting is the task.
9. **Tap the squares** (`spatial_span`, "Spatial Span"; Corsi block-tapping idea, D3): nine identical teal squares in a 3×3 grid light up in turn (saffron with a dot); the patient taps the same squares in order. 2 → 7 squares over levels 1–10, no square twice in one order. A separate game from Follow the Colours, so neither game's levels change meaning. Same hint and gentle replay as Follow the Colours.
10. **Where did it go?** (`object_location`, "Paired Associates (object location)"; PAL task idea, never named in the patient UI, D8): everyday objects (10 licensed photos, `docs/games/image-sources.md`) are shown one at a time in their boxes, "Next" moves on (no timer); then each object appears above the grid and the patient taps its box. Misplaced ones are shown again ("Here's where they were") for one more try: right on the second try = right with `hint_used`. Levels (objects/boxes): 2/4 · 2/6 · 3/6 · 4/6 · 4/9 · 5/9 · 6/9 · 6/9 household-only (more alike) · 7/9 · 8/9; boxes 108px. `errors` = first-try misplacements; `study_ms` = looking time; `reaction_ms` = median time to place.
11. **Delayed word recall** (`word_recall_delayed`, "Delayed Word Recall"; CERAD delayed recall, D4): after a finished Remember the Words session, the last round's words and pick list are kept on the device. At the start of the next game the patient opens, if 3–30 minutes have passed: "Earlier we saw some words. Which of these did you see?" (same pick list, at most 12). Too soon: kept; over 30 minutes or no other game: dropped. One round per word shown (right = picked); false alarms are `errors` on the first round. No level change; scored at the level the words were shown at (the last finished Remember the Words session's starting level); its own baseline; tracked when Remember the Words is in the core set. Nothing is shown about how it went.
12. **About Today festival question** (our own adapted item, not validated; D6): "Which festival comes next?" with 3 picture-and-word choices (the right one plus two that come later, so "next" is never in doubt). Asked as a 6th About Today round only in the 30 days before a festival the caregiver ticked (Settings → Festivals this family celebrates; none ticked = off, no default list). Festivals include Muharram and Milad-un-Nabi (moon-dependent). Dates per year from the Government of India central-government holiday lists (Delhi) in `frontend/src/games/dailyOrientation/festivals/2026.ts` and `2027.ts`; Eid dates depend on the moon. Add each new year's table before the year starts; without one the question is simply not asked. About Today sessions are complete with 5 or 6 rounds.

**No hidden timers (decided):** apart from Reaction Tap, nothing on a game screen ends by itself.

- **Memory Match:** the preview stays until the patient taps "I've looked — hide the cards". Difficulty = number of pairs only (there is no preview time any more).
- **Word Recall:** each word stays until the patient taps "Next word". The star distraction ends once 5 stars are tapped. The pick list has at most 12 words: every shown word plus new ones up to 12.
- **End of a session:** warm, varied encouragement (never a level number). The main button is "Next game" (the next game on today's list not finished today), or "Back to Home" when all are done; "Play again" is secondary.
- **Read aloud in games:** when on, each question is spoken with its answer choices, and the kind reply after answering.
- **First-time tutorial (games v2, research.md 3.4):** the first time a patient opens a game, a short spoken demo (spoken even when Read aloud is off, words also on screen, a hand showing one move), then one practice round at level 1 or easier, never stored. Patients who already played a game skip it. The caregiver can ask for it again per game.
- **Between rounds:** "Round X of 5" stays on the reply card, and the praise after a right answer varies from round to round.
- **"Say it again" on the round row (decided, branch `game-header-timeline`):** during a round, "Say it again" (when Read aloud is on) sits on the same row as "Round X of 5", at the row's end (the left in Urdu, `ms-auto`). It is a real button: 64px tall, icon beside the word, 20px text. If the row can't fit both, the button moves to its own row; text never shrinks. The round's question hands its spoken text up to the session (`SayItAgainSlot` in `games/QuestionRow.tsx`); outside a session (the practice round, the delayed word check) the button stays beside the question. "Round X of 5" is 22.5px on both the round and the reply card.
- **Sequence Recall:** after a wrong tap, the game gently replays the right order ("Here's how it went") before moving on.
- Each round records how long the patient looked before playing as `study_ms` on `GameRound` (nullable: Memory Match preview time, Word Recall total word-viewing time; empty for the other games). It is stored for the decline analysis but is not part of the composite score yet.

**Today's games (decided):** the patient's games list shows exactly 3 games per day, chosen by the server (`GET /me/games/today`, logic in `backend/app/services/today_games.py`).

- Slot 1 is always About Today (Daily Orientation), because daily orientation is our most important tracking signal.
- Slots 2 and 3 are the 2 core-set games (see "Core set" below) played least recently before today. Any session counts as played, including a stopped-early one. Ties are broken randomly with a seed based on the date, so the list stays the same all day.
- When the weekly voice task is due (from Milestone 8), it replaces slot 3.
- Once a game is finished today (a completed session), its button shows "✓ Done today", but the patient can still play it again.
- On the caregiver patient page, "Pin games" lets a caregiver fix slots 2–3 for that patient (two different levelled games). Unpinning returns to automatic.
- **Pins and tracking (pin-fairness, decided after the pilot):** with 4 core games, pinning slots 2–3 means the other 2 core games never come up in Today's games (and they are not in More games), so their baselines stop building.
  - Before saving, Pin games names them: "Join in order and Market day won't appear while these are pinned, so their tracking will pause", and says they can still be played from "See other games".
  - The elder page's insights flag core games not played for 3 days or more while others were played ("Not played for 3 days or more: …"), with each one's last play and, when pins are the cause, how to fix it (`caregiver_views.core_idle_insight`). Nothing is flagged while nothing is played at all; the activity insight covers that.
  - Pins don't expire on their own (recommendation in pin-fairness: a silent change would break the family's choice and the elder's predictable list; the flag above makes the cost visible instead).
- "Today" uses the app's local clock (`KHAYAL_UTC_OFFSET_MINUTES`, IST by default).

**Core set (decided for games v2, `docs/games/research.md` D7; built in `backend/app/services/core_games.py`):**

- Each patient has a **core set of 4 levelled games** for decline tracking, chosen to cover different domains (verbal memory, visuospatial memory, executive/speed, visuospatial/everyday function). The caregiver can change it on the patient page.
- Slots 2–3 of Today's games rotate only through the core set (least recently played, as above). About Today stays slot 1, and the voice task still replaces slot 3 when due. "Pin games" picks from the core set.
- Every other game is an optional **"More games"** game: playable any time and still recorded with its own warm-up and baseline, but not in the daily rotation and not part of decline alerts or the overall index unless it is in the core set. About Today always counts.
- **Who gets which set:** new patients get the default set (`DEFAULT_CORE`): Remember the Words (verbal memory), Where did it go? (visuospatial memory), Join in order (executive/speed), Market day (everyday function); the simulator plays the same set. Patients who had already played before games v2 keep their 4 games (migration 0012), so their baselines keep counting. The caregiver changes the set under Settings → Core games (4 different levelled games, each shown with its domain); pins that leave the set return to automatic.
- **Patient access (my proposal, within section 4):** once all of today's games are done, the end screen adds a secondary "More games" button. That screen shows 3 games outside the core set (`GET /me/games/more`, rotation below), so the 3-button rule holds and every game gets its turn.
- **More games rotation (decided, branch `more-games-rotation`).**
  - **Principles and reasons:**
    - **Few options:** choice overload and Hick's law. Decision time and the chance of giving up grow with the number of choices, which matters more with memory problems. So only 3 are shown at a time.
    - **Variety:** varied practice supports engagement and adherence in cognitive training. So every game outside the core set comes round.
    - **Fairness:** no game is silently hidden. Before this change a game could disappear for good; now only the family can hide one, on purpose.
    - **Predictability for people with memory problems:** the list and its order stay the same all day.
  - **Rule** (`services/today_games.py`, `rotate`):
    1. A game not offered on either of the last 2 days (or never offered) is offered today. With 3 slots and at most 5 games outside the core set, at most 2 are due at once. So every game appears at least once in any 3 consecutive days, whatever the patient plays (a 30-day simulation covers not playing, playing the first, all, at random, and playing only games from the full list).
    2. The remaining places go to the least recently played (never played first). Only plays before today count.
    3. Ties are broken by a shuffle seeded with the date.
    - Today's list is worked out once, stored with the offer history (`User.more_games_state`), and kept all day.
  - **"See other games":** one quiet link under the 3 (section 4 quiet-link rule, here on a secondary screen). It opens the full list (`GET /me/games/more/all`, title "All games"): today's 3 More games first, then every other levelled game, **core games included** (pin-fairness), least recently played first, so any game can always be reached. A core game played from there counts toward its baseline like any other session.
  - **"Hide these games":** a caregiver setting per elder (Settings, checkboxes; `User.hidden_games`, migration 0017).
    - Hidden games never appear in either list and leave the rotation.
    - Core games can't be hidden there. A hidden game that joins the core set is no longer hidden.
    - Hiding shows on the timeline.
- **Before this change** the list was the 3 least recently played games, counting today's plays too. So it changed during the day. Games the patient never played from it kept ranking low and could stay off the list for good: with 5 games and 3 places, the 2 most recently played (often from before games v2) only came back if the patient played the shown ones.
- **Caregiver charts:** the core games and About Today come first; games outside the set appear under "More games" only once played.
- The other games-v2 decisions (D1–D6, D8) are in `docs/games/research.md` section 6.

**Voice task (decided, Milestone 8):**

- **Picture:** an original flat illustration of a busy Indian home kitchen (`frontend/src/voice/KitchenScene.tsx`): a mother cooking at the stove, milk boiling over, a child on a stool reaching for the laddoo jar, a cat by a spilled glass, rain at the window. No text in the picture. Not a copy of the Cookie Theft picture.
- **Patient screen "Tell me about a picture":** the picture, "Tell me everything you see happening", one big Start button, then Stop with a simple live sound-level bar. No countdown; it stops by itself after 3 minutes. Then "Thank you, that was lovely." Read aloud speaks the instruction.
- **Due weekly:** offered when the patient has made no recording in the 6 days before today; it then replaces slot 3, and stays there marked "✓ Done today" once recorded.
- **Consent:** a caregiver toggle "Voice task enabled" per patient, off by default (on for Kamala in the seed). Turning it on records the consent date; turning it off clears it, hides the task and refuses uploads.
- **Upload:** WebM or Ogg (Opus) as the raw request body, at most 10 MB, stored under `data/uploads/speech/{patient_id}/` with `duration_ms`; `ml/speech/stub.py` runs on it (no transcript, no score).
- **Caregiver:** a "Voice recordings" section with date, length, authenticated playback and "Analysis coming soon". No made-up numbers.

## 8. API (prefix `/api`)

- `POST /auth/register`, `POST /auth/login`, `GET /auth/me`
- `GET /patients` (caregiver's patients), `POST /patients` (add an elder; replaces linking by email, Phase B)
- `GET /games/{game_type}/level`, `POST /sessions` (session + rounds, returns the new level), `GET /patients/{id}/sessions`
- `GET /patients/{id}/trend?game_type=` (scores + z-scores for charts)
- `GET/POST/PUT/DELETE /patients/{id}/reminders`, `POST /reminders/{id}/log`, `GET /me/reminders/today`
- `GET/POST/DELETE /patients/{id}/family` (photo upload: see below)
- `POST /speech` (audio upload: see below), `GET /patients/{id}/speech`

**File uploads (decided):** photos and audio are sent as the raw request body, one file per request, with the file's own `Content-Type` (e.g. `image/jpeg`, `audio/webm`). No multipart forms, so no `python-multipart` dependency.
- `GET /patients/{id}/alerts`, `POST /alerts/{id}/ack`
- `POST /feedback`, `POST /feedback/{id}/voice`; admin: `GET /admin/overview`, `/admin/health`, `/admin/feedback?status=`, `POST /admin/feedback/{id}/status`, `GET /admin/feedback/{id}/voice`, `/admin/users?q=&role=&kind=`, `/admin/log?action=`, `/admin/research-export` (Round 2 batch 3)
- `PATCH /patients/{id}` takes `language`; `POST /me/voice-check` (elder's device; Round 2 batch 5)
- `GET /me/games/more/all` ("See other games"); `PATCH /patients/{id}` takes `hidden_games` (more-games-rotation)
- `GET /patients/{id}/faces`, `PUT /patients/{id}/family/{mid}/faces`, `GET /me/faces`; `POST /patients/{id}/consents` takes `kind: "face"` with `members_agreed` and `guardian_for_minors` (face-recognition)
- `GET /me/mood/today`, `POST /me/mood`, `GET /patients/{id}/mood?days=`; `GET/POST /patients/{id}/memories`, `PUT/DELETE /patients/{id}/memories/{mid}`, `POST/GET/DELETE …/memories/{mid}/photos[/{photo}]`, `POST/GET/DELETE …/memories/{mid}/voice` (Round 2 batch 4)
- `GET /caregiver/glance`, `GET /patients/{id}/insights`, `GET /patients/{id}/weekly`, `GET /patients/{id}/timeline?days=&kinds=`, `GET /patients/{id}/report?days=` (caregiver views, Round 2 batch 2)

Every route checks the role and the care link. A patient can only see their own data; a caregiver can only see linked patients.

## 9. Milestones

Build one at a time. Each one ends with: app runs, tests pass, README updated, git commit.

1. **Skeleton**: repo structure, FastAPI health route, Vite app with routing, Tailwind, the accessible `Layout`/`BigButton` components, one command to run each side, README.
2. **Auth + roles**: register/login, JWT, patient and caregiver home pages, care links, seed script with 1 caregiver + 3 demo patients.
3. **Games + adaptive engine**: Memory Match and Sequence Recall first, session/round storage, `rule_based.py` with unit tests, level persists between sessions.
4. **Remaining games**: Word Recall, Daily Orientation, Reaction Tap.
5. **Reminders**: caregiver CRUD, patient "Today" screen with big Done buttons, missed-reminder alerts.
6. **Family + Who Is This?**: caregiver photo upload with name and relation; patient photo grid that says the name and relation aloud.
7. **Decline tracking + dashboard**: simulator, z-score module with tests, alerts, caregiver dashboard with Recharts trend lines per game, alert list, session table.
8. **Voice task**: browser recording (MediaRecorder) of the "Cookie Theft"-style picture description, upload, stub result, list on the dashboard.
9. **Polish**: empty states, loading and error states, an accessibility pass against section 4, demo-mode seed with 90 days of simulated history, screenshots for the report.

## 10. Conventions

- Type everything (TypeScript strict, Python type hints). No `any`.
- Backend: routes are thin; logic goes in `services/` and `ml/`.
- Never commit `data/`, `.env`, uploads or model weights.
- Every model change ships with an Alembic migration (`backend/migrations/versions/`, autogenerate then review). Never wipe the dev database to change the schema.
- Keep all user-facing patient text in `frontend/src/i18n/en.ts`, with the same keys in `hi.ts` and `ur.ts` (read through `src/copy.ts`). Caregiver text lives in `frontend/src/i18n/caregiver/sections/*.ts` (English `en` and Hindi `hi` in each file, read through `t` from `src/t.ts`); text the server writes for caregivers also goes out as message keys (`backend/app/services/messages.py`, templates in `sections/server.ts`). After changing any of them, run `npm run i18n:review`.
- Frontend tests (`src/test/setup.ts`, decided in `test-stability`): no real network. Read-only panels (mood, weekly card, timeline, insights, devices, consents, share links, game catalog, glance) answer with empty data from the shared test adapter; any other request a test didn't mock fails that test. The caregiver and admin pages are loaded once per test file before its tests, and `findBy`/`waitFor` wait up to 8 s (per-test limit 20 s).
- Ask before adding a new dependency that is not listed in section 2.
- When unsure about a product decision, stop and ask; don't guess.

## 11. Real pilot plan (decided)

Khayal moves from a public demo to a **real product: an invite-only pilot**. This overrides "deployment" being out of scope in section 1. Hosting stays on the free Voroa tier for now (section 2). Three phases, each on its own branch, each ending with: tests pass, screenshots, commit, push, merge into `main` (no squash), then stop for review.

- **Phase A: brand + landing page** (branch `brand-landing`).
  - Palette "deep teal + saffron": deep teal primary (about #0E5E63, scale 50–950), saffron/marigold accent (about #F2A33A, scale), warm ivory ground (about #FBF7EF), ink text, success/warning/danger tuned to teal. Every text/background pair meets WCAG AA (patient body text aims for AAA). Contrast table: `docs/brand/palette.md`. It replaces the indigo tokens everywhere.
  - An original logo ("thought + care": a thought bubble that also reads as care, in teal with a saffron dot like the dot of خ): full logo, mark, monochrome, favicons (SVG + 32/180/512 PNG), og-image 1200×630. Concepts: `docs/brand/logo-concepts.md`.
  - A landing page at `/` for every signed-out visitor: sticky header, hero, how it works, for elders/families/doctors, features, the science (honest: not a medical device, does not diagnose; a B.Tech CSE471 research project), privacy & safety, FAQ, final call to action, a "Request an invite" form (stored in a table, rate-limited), and a footer (Privacy and Terms placeholders, contact email from `KHAYAL_CONTACT_EMAIL`, "Made in India").
  - Visual world: an Indian courtyard home (lime-plaster ivory, painted teal doors, marigold, jaali light). The direction contract is in the Impeccable surface brief.
  - Motion with the `motion` library (approved): gentle and 150–400 ms ease-out, off under prefers-reduced-motion.
  - Demo mode keeps working behind `KHAYAL_DEMO_MODE`.
- **Phase B: real pilot** (branch `real-pilot`, decided):
  - Sign-up only through a single-use invite link (14 days) made on the admin page (`KHAYAL_ADMIN_EMAILS`; admins use `/setup`), or a family share link. Links are stored as hashes and shown once.
  - Elders have no email or password: a caregiver adds them and pairs their device; each paired device is a revocable session.
  - Consent records (DPDP Act 2023) with policy version and time: sign-up, adding an elder (family/guardian; elder agreed or legally authorised), separate photos and voice opt-ins. Withdrawing photos or voice deletes that data.
  - Privacy policy and Terms drafts ("Draft — pending review"); "not a medical device" in the terms, on the dashboard and under every alert.
  - Change password (signs out other sessions), admin reset links (48 h), export my data (zip), delete my account (type DELETE). Passwords at least 10 characters.
  - Demo mode off in production; nothing expires on its own; the admin removes demo accounts once. Backups (decided): the free Voroa database has no backups and is reachable only inside the workspace, so the admin downloads **Admin → Download full backup** weekly (a zip: one JSON file per table, `manifest.json` with the migration revision, every photo and recording; admin-only, one per 10 minutes, logged) into `data/backups/voroa/`, newest 8 kept. Disaster recovery: `python -m app.restore_backup <zip>`, only into an empty database at the same migration revision. Upgrading the database to Starter (₹299/month, automatic daily backups) is recommended before real families join. `scripts/backup-voroa.ps1` is only for databases reachable from outside with a matching `pg_dump` version.
- **Phase C: redesign of the patient and caregiver UI for daily use, with motion** (section 4 rules still hold).

## 12. Round 2 plan (decided)

Five batches, built one at a time, each on its own branch. Each batch ends with: tests (SQLite + Postgres + frontend + ML), screenshots, merge into `main`, push, then stop for review. Sections 0 and 4 apply throughout.

1. **Learning-based difficulty** (branch `adaptive-bandits`; research, `ml/` only, not live by default).
   - Contextual bandits behind the `next_level(current_level, recent_rounds)` interface: LinUCB, Thompson sampling, and a small neural bandit (PyTorch, `ml/` only, run from `ml/.venv`).
   - Actions: level −1, 0 or +1.
   - Context: last-session success rate, success trend, median RT vs baseline, hints, errors, stopped early, days since last play.
   - Reward: closeness of the next session's success rate to 0.70, minus a penalty for a stopped-early session.
   - Safety: at most ±1 per session, levels clamped to 1–10, and the rule engine decides whenever the bandit is unsure.
   - Evaluation: compare with the rule engine in the simulator (healthy, MCI and moderate; at least 5 seeds) on:
     - time in the 60–80% zone;
     - stopped-early rate;
     - level oscillation;
     - cumulative regret;
     - decline detection per engine (does adaptive difficulty hide decline?).
   - Output: `ml/results/adaptive_eval.md`, `.csv` and charts.
   - Setting `KHAYAL_ADAPTIVE_ENGINE=rule` (default) or `bandit`. Production is not switched.
   - **Built** (`ml/adaptive/bandit.py`, `neural.py`, `prior.py`, `evaluate.py`; results in `ml/results/adaptive_eval.md`):
     - Engines: LinUCB, linear Thompson sampling, and a bootstrapped ensemble of 5 MLPs.
     - The bandit never raises the level after a stopped-early session or a success rate of 40% or less, and never lowers it after 5/5.
     - The simulator gained an opt-in `frustration`: more stopping early when a level is too hard.
     - `KHAYAL_ADAPTIVE_ENGINE=bandit` uses Thompson sampling, warmed on a small seeded simulated cohort at first use, then replays the patient's own sessions. No weights are stored.
   - **Result:** no bandit beats the rule engine clearly.
     - Regret: Thompson sampling is lowest (0.047 vs 0.050 per decision), with slightly fewer stopped-early sessions.
     - Time in the 60–80% zone: the rule engine is highest (54% vs 48–50% for the bandits).
     - Decline detection: the bandits do not hide decline; they exaggerate it. They lower MCI patients' levels faster, and the composite multiplies by level. MCI detected rose from 0.81 to 0.91–0.96, and false alarms rose from 0.10 to 0.14–0.27.
     - Recommendation: keep the rule engine.
2. **Caregiver redesign and reports**:
   - a mobile-first "Today at a glance" card per elder;
   - plain-language insights, with the numbers one tap away;
   - a per-elder timeline that can be filtered;
   - a weekly summary card;
   - a print-optimised doctor report (browser "print to PDF", no new dependency).
   - **Built** (decided in batch 2; screenshots and a sample PDF in `docs/caregiver/screens/`):
     - **Dashboard:** one "Today at a glance" card per elder (`GET /caregiver/glance`), in one column on a phone and two on wider screens. Each card shows:
       - the status word;
       - games done today out of today's 3;
       - today's medicines (taken / not sure / missed / to come);
       - alerts that need a look;
       - when they were last active;
       - the ONE next action.
     - **Next-action order** (`services/caregiver_views.next_action`):
       1. a medicine dose they weren't sure about;
       2. a missed medicine dose today;
       3. new alerts;
       4. no paired device;
       5. no reminders yet;
       6. no game for 3 days;
       7. otherwise "Nothing needs you today", which links to the weekly card.
     - **Card order:** a dose to check, a missed dose or alerts come first, then Declining, Watch, Stable, Learning. The dashboard shows no z-scores.
     - **Insights** (`GET /patients/{id}/insights`): plain sentences at the top of the elder page, each with its numbers on tap ("Numbers").
       - Activity: days played out of the last 7.
       - Medicine doses this week: not sure, missed, or all taken.
       - Games grouped as memory, thinking and everyday, or About Today, using the shared scale: "steady this month" (z ≥ −0.5), "a little lower" (Watch), "lower" (Declining).
       - "Still learning their normal" for games without a baseline.
       - Order: needs attention first, then good news, then the rest. The summary card no longer shows the index number; the charts still do.
     - **Weekly card** "This week": the last 7 days (today included) against the 7 before, in numbers and words. It covers:
       - days with a game, games finished and rounds right;
       - medicine doses taken, and doses missed or not sure;
       - reminders done, alerts and recordings.
     - **Timeline** (`GET /patients/{id}/timeline?days=&kinds=`): a closed section on the elder page with day headings.
       - Filter chips: games, reminders, alerts, recordings, settings changes. Periods (changed in `game-header-timeline`): **Today** (the default, `days=0`, since local midnight), 7, 30 or 90 days. The server returns only the chosen range, 100 events a page; "Load more" asks for the events before the oldest one shown (`before=`). With nothing today: "Nothing yet today" and a "Show last 7 days" button. The caregiver's last choice is remembered on that device (`khayal.timelineRange`).
       - Settings changes come from a new `PatientEvent` table (migration 0013): city, core games, pins, festivals, reminders added/changed/removed, family members added/removed, tutorial reset.
       - Consents and device pairing/sign-out come from their own tables.
       - A reminder log written on another day is shown at the reminder's own time.
     - **Doctor report** (`/caregiver/patients/:id/report`, `GET /patients/{id}/report?days=30|90`): A4 print CSS, and "Download PDF" opens the browser print window (no library). It contains:
       - elder name, period and date made;
       - overall status with the index;
       - per tracked game: sessions, score in the first half → second half, status with z, and a sparkline from 0;
       - medicine doses (and all reminders), alerts in the period, voice recordings;
       - family notes;
       - the "not a medical device / not a diagnosis" statement.
       - Notes are typed on the page and printed, not saved. The demo banner is hidden in print. The sample is 2 pages.
     - Mood joins the report and the timeline in batch 4.
     - "Export my data" includes the settings changes.
3. **Admin**:
   - pilot overview (active families, sessions per day, invite funnel, retention);
   - system health (uptime, last cron tick, DB size vs 1 GB, days since the last full backup);
   - a feedback inbox;
   - an anonymised research export behind a new versioned, withdrawable research consent;
   - user search and an admin activity log.
   - **Built** (decided in batch 3; screenshots in `docs/admin/screens/`):
     - **Admin page:** five tabs (Overview, Feedback, People and invites, Data, Activity log). The open tab is in the address, e.g. `/admin#feedback`.
     - **Pilot overview** (`GET /admin/overview`): demo accounts are left out of every number.
       - A **family** is one elder with their family. It is **active** in a period when the elder played a game or ticked a reminder themself.
       - Tiles: families, active in the last 7 and 30 days, family accounts.
       - A games-per-day bar chart for the last 30 days.
       - **Funnel:** requested → approved → invite links made (including direct invites) → signed up → elder's device paired → active in the last 30 days.
       - **Retention ("still playing after N days")** for 7 and 30 days: of the elders whose first game was at least N days ago, the share who played again N or more days after their first game.
     - **System health** (`GET /admin/health`):
       - server up since: the process start, i.e. the last wake on the free host;
       - last external cron tick and last housekeeping run;
       - database size against 1 GB (`pg_database_size` on Postgres, page count × page size on SQLite), with a warning from 80%;
       - days since the last "Download full backup", with a warning after 7 days or when there has never been one.
       - These times are stored in a new `system_state` table.
     - **Feedback:**
       - Caregivers: "Send feedback" in the header: Something was hard / I liked this / Something else, plus a message.
       - Patients: a quiet "Tell us something" link under Done in the Settings sheet. The sheet keeps its 3 main controls; the link is a fourth, quieter one (accepted, section 4 "Quiet links"). It opens two big choices ("Something was hard" / "I liked this", plus Back). The next step has a few words, a voice note (only when the elder's voice opt-in is on; stops by itself after 1 minute) and Send.
       - Limited to 10 per hour per person.
       - Admins mark each item read or resolved, or reopen it, and can play voice notes.
       - Withdrawing the voice opt-in deletes feedback voice notes. Deleting an account deletes its feedback. "Export my data" includes it.
     - **Research consent:** a separate, optional, withdrawable consent per elder ("Research" in the elder's privacy section), recorded with `RESEARCH_POLICY_VERSION`. Withdrawing deletes nothing; later exports leave the elder out, and the consent text says past exports can't be called back.
     - **Research export** (`GET /admin/research-export`, admin only, 5 per hour, logged): a zip of `sessions.csv`, `reminders.csv` and `README.txt`.
       - Only consented, non-demo elders are included.
       - Each elder gets a random ID that is new in every export, and dates become day numbers from that elder's first record.
       - No names, emails, cities, photos, recordings, reminder titles or notes.
       - Mood is added in batch 4.
     - **User search** (`GET /admin/users?q=&role=&kind=`): name or email, role, real or demo.
     - **Activity log** (`GET /admin/log?action=`, new `admin_log` table) records approve/decline request, direct invite, revoke invite, reset link, demo removal, full backup, research export and feedback status changes.
     - Migration 0014 adds `system_state`, `feedback` and `admin_log`. The research consent is a new consent kind and needs no schema change.
4. **Mood and memory book**:
   - a daily optional mood question on Home (Good / Okay / Not so good / Skip), shown to caregivers and in the doctor report, with no alert changes;
   - a reminiscence "Memories" book (photos, story, optional family voice note), placed without breaking the 3-button Home.
   - **Built** (decided in batch 4; screenshots in `docs/mood-memories/screens/`):
     - **Mood check-in:** the first time Home opens each day, "How are you feeling today?" replaces Home.
       - Three answers (Good / Okay / Not so good, lucide icons with the words) count as answer options. "Skip for today" is the one action. Everything fits 375 × 812.
       - After an answer: "Thank you for telling me." For "Not so good" it adds "I hope the day gets a little gentler." Then Continue. Nothing moves on by itself, and the wording never gives advice.
       - Stored once per day in `mood_checkins` (mood null = skipped); answering again the same day changes it.
       - Caregivers see a 30-day mood strip (icon + word per day) under the overall trend and above the game charts, a Mood filter on the timeline, "Days feeling good / not so good" on the weekly card, and a Mood section in the doctor report (counts and the longest run of "not so good" days).
       - The research export gains `mood.csv`. No alert rule uses mood; `ml/notes/mood_covariate.md` lists how it could be used later.
     - **Memory book:**
       - **Placement:** the second side of "Who is this?". A two-way People / Memories switch sits at the top of that screen (its navigation); Home keeps exactly 3 buttons.
       - **Patient side:** memories appear as photo tiles (game pieces). An open memory shows its photo (tap for the next one, "Photo 1 of 2"), title and story, with "Read it to me" (the story, spoken even when Read aloud is off) or "Listen" (the family's voice note), and "Next memory" (or Back when there is only one). The elder sees only pages with at least one photo.
       - **Caregiver side:** a "Memory book" page (link on the elder page) to add a memory (title, story, 1–5 photos, an optional voice note recorded in the browser, up to 5 minutes), edit it, add or remove photos, replace or remove the voice note, and delete it after a confirmation.
       - **Consent:** pages need the photos opt-in; voice notes also need the voice opt-in. Withdrawing photos deletes every page; withdrawing voice deletes only the voice notes.
       - Pages are in "Export my data" (with their files), deleted with the account, and adding or removing one shows on the timeline.
     - Migration 0015 adds `mood_checkins` and `memory_entries`. Memory files are stored under `memory/{patient_id}/`.
5. **Hindi and Urdu**:
   - i18n for the patient screens and read-aloud;
   - the caregiver UI in English and Hindi;
   - Urdu right-to-left with Noto Nastaliq Urdu, Hindi with Noto Sans Devanagari;
   - localised game content;
   - a translation review file at `docs/i18n/review.md`, marked "draft — needs native-speaker review".
   - **Split (decided):** batch 5 is the patient app in Hindi and Urdu. Caregiver Hindi is **batch 5b**: every caregiver string goes through a `t()` lookup in the same way, before any further work.
   - **Built** (batch 5; screenshots at 375 × 667 in `docs/i18n/screens/`):
     - **Where the words live:**
       - `frontend/src/i18n/en.ts` is the source (type `Copy`); `hi.ts` and `ur.ts` have the same shape, so a missing key fails the build.
       - `src/copy.ts` picks the elder's language once, when the app starts, from the device (`khayal.lang`, `src/i18n/language.ts`).
       - A change saves the new language and reloads the app, so every screen switches together.
       - Pairing, the demo, sign-in and sign-up stay English: the elder's language isn't known yet when pairing, and the others are for family members.
     - **Language setting:**
       - The caregiver sets it per elder under Settings → Language (English / हिन्दी / اردو): `User.language`, migration 0016. The patient never has to find it.
       - The elder's phone switches the next time the app comes to the front (it re-reads `/auth/me`).
       - A language change shows on the timeline.
     - **Words:**
       - Everyday spoken Hindi and Urdu ("दवाई" / "دوائی", not "औषधि"; "दबाइए" for tap); digits stay 0–9. Lines that would need a noun's gender are written so they don't ("चाबी: किस ख़ाने में?").
       - Game content is localised:
         - Word Recall uses the common spoken word for each of the same 24 concrete things.
         - Days, months, seasons, times of day, cities and festivals are translated.
         - "Set the clock" says times the way people do (साढ़े / सवा / पौने, डेढ़ and ढाई; ساڑھے / سوا / پونے, ڈیڑھ, ڈھائی), and spells numbers out at level 9.
         - Market day items keep their prices, and Urdu keeps "₹35" left to right inside the sentence.
         - Family relations become "आपके पोते" / "آپ کے پوتے".
     - **Urdu layout:**
       - `dir="rtl"`, Noto Nastaliq Urdu (`@fontsource/noto-nastaliq-urdu`), line height about 2 (1.6 inside buttons), headings at the 32px minimum.
       - Direction arrows flip (`.flip-rtl`). The English demo banner stays left to right.
       - Hindi uses Noto Sans Devanagari after Atkinson Hyperlegible.
     - **Short phones:** under 700px tall, the page padding, greeting size and Home card text shrink a little, and Urdu's line height drops to 1.75 (1.45 in buttons). Home's 3 buttons and a game's answers stay on screen at 375 × 667 in all three languages. Text stays ≥ 20px.
     - **Read-aloud** (`src/readAloud/voices.ts`):
       - Each language picks a matching voice (hi-IN; ur-IN or ur-PK).
       - Urdu without an Urdu voice uses a Hindi voice that speaks the **Hindi twin** of each Urdu sentence (`src/i18n/speechTwin.ts`), because a Hindi voice can't read Urdu script. Names the family typed are spoken as written.
       - With no voice for the language, Read aloud stays silent rather than reading the script with an English voice.
       - The elder's phone reports what it found (`POST /me/voice-check`, stored in `User.voice_check`). The caregiver sees it under Settings → Language: "No Urdu voice, so Urdu is read aloud with a Hindi voice", or how to add a voice.
       - Tested on this Windows 11 PC: Chrome lists only English voices (Microsoft David, Ravi, Heera, Mark, Zira). Hindi needs Windows' Hindi speech pack or Chrome's online Google हिन्दी voice. Android Chrome could not be tested here; the phone's own report covers it.
     - **Review:** `docs/i18n/review.md` (`npm run i18n:review`) lists all 423 strings by screen as key | English | Hindi | Urdu | Hindi status | Urdu status. Rows are `draft` until Jan marks them; regenerating keeps the marks.
   - **Built, batch 5b: caregiver screens in English and Hindi** (branch `caregiver-hindi`; screenshots in `docs/i18n/caregiver-screens/`):
     - **Scope:** dashboard, the elder page (summary, alerts, insights, weekly card, charts, timeline, sessions, voice recordings, privacy, pairing and settings), reminders, family photos, the memory book and the doctor report. Account (apart from its language choice), admin and sign-in stay English for now.
     - **Each caregiver chooses their own language** in Account ("Language for your screens": English / हिन्दी). It is saved on their account (`User.language`, which for a caregiver is their own screen language; `PATCH /auth/me`, no migration) and on the device (`khayal.cgLang`), separately from every elder's app language (`khayal.lang`). A change reloads the app; signing in on another device brings the choice along.
     - **Where the words live:** `frontend/src/i18n/caregiver/sections/*.ts`, one file per screen group, each with English `en` and Hindi `hi` of the same type, so a missing key fails the build. `src/t.ts` picks one at start-up and exports `t` (e.g. `t.dashboard.title`, `t.reminders.dueAt(time)`), `LOCALE` (`en-IN` / `hi-IN`), `timeText` / `dateTimeText` (Hindi times as on the elder's screens: "शाम 4:46") and `serverText`.
     - **Text the server writes** (next actions, insights, timeline lines, settings changes, alert messages, decline explanations) comes with `*_i18n`: a list of `{key, params}` (`backend/app/services/messages.py`). Text made on request is built from these messages; stored English (alerts, settings changes) is read back into messages with the same templates, so older records show in Hindi too. Values are raw (game types, "HH:MM", ISO dates, codes) and are formatted by the screen. Unknown text shows the server's English. `test_messages.py` checks that the frontend's English templates match the server's.
     - **Words:** everyday spoken Hindi for families, polite "आप" + "-एँ"; loanwords families use stay (रिमाइंडर, अलर्ट, सेशन, लेवल, फ़ोटो, डैशबोर्ड). Glossary at the top of `sections/common.ts` (दवाई, खुराक, मुख्य खेल, यादों की किताब, डॉक्टर के लिए रिपोर्ट, फ़ोन जोड़ें, आवाज़ वाला काम, घटनाक्रम). Hindi caregiver game names (जोड़ी मिलान, शब्द याद करना, …); the doctor report adds the clinical English name in brackets. Names, titles and notes the family typed stay as typed; relations chosen from the list are translated. Digits stay 0–9. Server validation messages (e.g. an upload error's reason) stay English.
     - **Review:** `docs/i18n/review.md` has a second part, "Hindi caregiver screens", with every caregiver string (keys `cg.…`) by screen group as key | English | Hindi | Hindi status, all `draft — needs native-speaker review`.
     - **Follow-ups (approved after 5b, branch `cg-followups`):**
       - **Relations:** a son's and a daughter's children are told apart. The family page offers "Grandson (son's son)", "Grandson (daughter's son)", "Granddaughter (son's daughter)" and "Granddaughter (daughter's daughter)" (stored in English), shown as पोता / नाती, पोती / नातिन for Hindi caregivers. The elder hears "आपके नाती" / "آپ کے نواسے" and sees the relation word under each photo (Grandson, नाती, نواسا), never the stored English. Plain "Grandson" / "Granddaughter" stay valid for older records (caregiver Hindi: "पोता या नाती"; elder: पोता / پوتا as before) and are offered in the dropdown only when editing such a record.
       - **Core-games chips and festival names** on the caregiver page use the caregiver's own language, not the language of the phone the page is open on.
       - **Server reasons** for uploads and not-found records (e.g. "Photos must be 5 MB or smaller.") are shown in Hindi (`t.common.serverErrors`, `serverDetail` / `describeError` in `src/t.ts`); `test_messages.py` checks every reason the upload routes send has an entry. Other server reasons stay English.

## 13. Family face recognition (decided, branch `face-recognition`; CSE471 computer-vision module)

Design and decisions: `docs/vision/design.md` (approved with answers 1–5). Evaluation:
`ml/results/face_eval.md`, `ml/results/face_speed.md`. Reference pipeline and the exact browser port spec:
`ml/vision/README.md`.

- **What the elder gets:** "Who is this?" shows a big "Use camera" button when face recognition is on and at least
  one person has usable face data. The camera screen:
  - live view with a face oval and one line of guidance;
  - a result card spoken aloud ("This is Rahul, your grandson", in English, Hindi or Urdu), with "Again" and
    "Back to the photos";
  - nothing ends by itself.
- **Models (decided):** YuNet 2023mar (MIT) and SFace 2021dec **fp32** (Apache-2.0; int8 until face-fp32), both from
  the OpenCV Zoo, run with `onnxruntime-web` (MIT; approved) in the browser. No MediaPipe.
  - The files are committed in `frontend/public/models/vision/` with their LICENSE files, and a test checks their
    SHA-256.
  - They are fetched only when the camera screen (or the caregiver's enrolment) needs them, with progress, cached in
    Cache Storage.
  - The runtime's wasm is served from our own site, never a CDN.
- **Pipeline** (`frontend/src/vision/`):
  - YuNet at its fixed 640×640 input (picture at the top left, black padding), the same decode and NMS as OpenCV;
  - 5-point similarity alignment to 112×112;
  - SFace → 128-d, L2-normalised.
  - Parity with OpenCV is tested on the same input tensors (`parity.test.ts`).
- **Never a wrong name** (`match.ts`, `settings.ts` = `ml/results/face_thresholds.json`, checked by a test):
  - name a person only if their best cosine ≥ **0.490**, they lead the second-best person by ≥ **0.16**, and the
    same person wins **3 of the last 4** good frames (fp32; int8 had 0.495 / 0.18);
  - otherwise "I'm not sure who this is. Try again, a little closer."
  - One face at a time. Frames outside the quality limits get guidance: closer, more or less light, hold still,
    look at the camera.
  - LFW result (fp32): 98.8% named correctly with 3 photos per person, 0.000% members given a wrong name, 0.007% of
    outsiders named.
- **Enrolment** happens in the caregiver's browser from the existing family photos:
  - exactly one clear face (stricter limits than camera frames);
  - only the vectors are stored (`face_embeddings`), never a crop;
  - each photo shows "Used for the camera" or why not (group photo, no clear face, blurry, too small, too dark,
    turned away);
  - "N clear photos for the camera", with a nudge to reach 3;
  - a person is re-read automatically after new photos are uploaded.
- **Privacy (DPDP Act 2023):**
  - a separate, versioned opt-in ("Face recognition", off by default, only while photos are on) with two recorded
    confirmations: the pictured family members agreed, and a parent or guardian agreed for anyone under 18;
  - deleting a photo or person, withdrawing face recognition or photos, or deleting the account deletes the face
    data straight away;
  - included in "Export my data";
  - camera frames are processed in memory only, never stored, uploaded or logged, and the camera stops when the
    screen is left;
  - privacy policy draft section 4a.
- **Research comparisons in `ml/` only:** InsightFace buffalo_s (non-commercial research) and the SFace int8 file.
  They are downloaded into gitignored `ml/vision/weights/`, never committed or shipped, with licences cited in the
  results. Fairness on South Asian faces is a stated limitation until RFW access arrives (Jan requested it).
- **Speed (measured, `ml/results/face_speed.md`):** int8 is slow in onnxruntime-web. Re-measured on an idle laptop
  at 6× CPU throttling (cheap phone): int8 about 3.6 s per frame, about 11 s to a name; fp32 about 1 s per frame,
  about 3 s to a name. (The first measurement, 8.6 s vs 2.3 s, ran while the laptop was busy.)
- **fp32 shipped (decided, branch `face-fp32`):**
  - the 38.7 MB file is committed (SHA-256 = OpenCV Zoo's own, checked by a test); int8 moved to `ml/vision/weights/`
    as a comparison;
  - the evaluation was re-run with fp32 as the shipped model (T 0.490, m 0.16; frame sharpness ≥ 37; family photos
    brightness ≥ 13);
  - face data is tagged with its model. Rows from int8 are never compared: the elder's "Use camera" needs face data
    from the current model, and the family page asks for one "Update face data", which replaces them;
  - the browser cache moved to `khayal-vision-v2`, and the old one (with the int8 file) is deleted on first use.
  - Still open: cross-origin isolation for multi-threaded wasm.

