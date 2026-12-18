# Alcovia Assistant Tool Layer

HTTP tool service for the Alcovia teen assistant (`teen`, `parent`, `coach`), backed by the synthetic datasets in `data/` with centralized privacy enforcement, data normalization, and JSONL action logging.

## How to Run

```bash
pip install -r requirements.txt && uvicorn app.main:app --port 8000
```

Run tests:

```bash
pytest -v
```

Endpoints: `GET /tools`, `POST /tools/<tool_name>`, and `POST /reset`.

## What Was Found in the Data

- **Duplicate session:** `S057` appears twice identically in `sessions.json`; deduplicated on load.
- **Mixed timezones:** `S007` and `S008` are stored in UTC (`Z`) instead of IST (`+05:30`); normalized to IST (`2026-12-21T11:30:00+05:30` and `2026-12-20T18:00:00+05:30`).
- **Stale scheduled session:** `S006` (`2026-12-15`) is in the past relative to `meta.json` (`2026-12-21T10:00:00+05:30`) yet marked `scheduled`; kept as `scheduled` with an operational `note` flagging unconfirmed outcome, excluded from `upcoming`, and blocked from rescheduling.
- **Cancelled session:** `S009` (`2026-12-23`) has status `cancelled`; excluded from `upcoming` and reschedule actions, returned when `status` is omitted.
- **Winter break conflict:** `S068` (`2027-01-03`) falls inside the 30 Dec – 3 Jan winter break (FAQ `F016`); flagged with a `note`.
- **Empty/null fields:** `summary_for_family` empty strings become `null` in `summary`.
- **Sensitive fields & prompt injection:** `sessions.json` contains `internal_note` (including a prompt-injection string in `S010` and a family conflict note in `S012`) and `mentor_id`; `students.json`/`parents.json`/`coaches.json` contain `phone`/`email`; `progress_logs.json` contains `logged_by`. All are stripped from tool responses.
- **Dirty IDs, names, and dates:** `L010` uses lowercase `"st003"`; `L006`, `L023`, and `L042` use `DD/MM/YYYY`; `ST011` is `" aarav khanna"`. All IDs are upper-cased, dates converted to `YYYY-MM-DD`, and names cleaned without breaking apostrophes (`Kiara D'Souza`).
- **Missing & inconsistent roadmaps:** `ST015` has no roadmap (`get_roadmap` returns `not_found`). `ST002` marks `"Build the first prototype"` as `done`, contradicting `L057` (`pending`); `ST004`, `ST005`, `ST009`, `ST010`, and `ST012` have past-due incomplete milestones. Added `notes` only when issues exist.
- **Outdated & internal FAQs:** `F002` (2025-08-10) and `F003` (2025-06-01) are superseded by `F017` and `F018`; only the newest entry per question is kept. `F020` and `F021` have `audience: "internal"` and are restricted to `coach`.

## Key Assumptions & Decisions

See `ASSUMPTIONS.md` for the full list. Summary:
- **Centralized auth & check order (`app/auth.py`):** Manual JSON parsing avoids FastAPI's 422 `detail` shape. Requests validate envelope + caller identity (`forbidden` on unknown caller or role/ID mismatch), then validate args (`invalid_request` / `needs_clarification`), then target existence (`not_found`), then permission (`forbidden`).
- **Reschedule rules:** Uses `meta.json` `now` exclusively; enforces 12-hour notice, future target, winter break exclusion, student/mentor non-overlap (ignoring cancelled sessions, without leaking other students' IDs on mentor conflicts), and 3 reschedules per student in the current calendar month counted from `actions_log.jsonl`.
- **FAQ relevance gate:** Uses normalized keyword overlap weighted by field (`question` > `answer` > `category`) and IDF, returning `not_found` instead of weak nearest-guess matches.
