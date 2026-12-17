# Keeping the reports: storage for the live app

The live demo runs on Streamlit Community Cloud, and that platform has two
habits the team has already met:

* **The disk is not permanent.** Every restart, redeploy or wake-up starts a
  fresh container from the GitHub repository. Anything the app wrote -
  `matab.db`, the uploaded photos - is gone. That is why the live site showed
  zero reports after it had been asleep.
* **The app sleeps.** After a stretch without visitors (about 12 hours) the app
  stops, and the next visitor has to press a button to wake it.

Neither of these is a bug in the app. They are how the free tier works, and
both have a free fix.

## What the app does now

`database.py` keeps its SQLite schema, and `app/storage/` decides where that
schema lives:

| Configuration | Where reports, defects and photos go |
| --- | --- |
| nothing set | `matab.db` inside the container: lost on restart |
| `MATAB_DATABASE_URL` set | a Postgres database outside the container: survives everything |

The switch is one secret. No code changes, no migration script: the app creates
its tables in the new database the first time it connects.

**Where the live app stands (December 17, 2026):** the second row is the one in
use. The Streamlit app's secrets hold `MATAB_DATABASE_URL` for a Neon project in
`eu-central-1`, and the Specialists page names that host in its "Where reports are
kept" card. Reports saved before a restart are still there afterwards, with their
photos, because the photo bytes travel in `report_images` rather than on the
container's disk.

Photos moved into the database with their report (`report_images`), so a report
and its picture can never be separated by a restart. They are shrunk to a
maximum of 1600 px and JPEG quality 85 before storage - a 3 MB phone photo
becomes roughly 200-400 KB - which is what lets a free 1 GB database hold
thousands of reports.

## The options, checked December 2026

| Option | Free allowance | Does it keep data when nobody opens the app for a week? | Needs |
| --- | --- | --- | --- |
| **Neon** (Postgres) | 100 projects, 1 GB storage per project, 100 CU-hours per month, 5 GB egress | **Yes.** Compute sleeps after 5 minutes and wakes on the next query; the project is never paused for inactivity | one free account, no card |
| Supabase (Postgres + file storage) | 500 MB database, 2 active projects | **No.** A free project with low activity is paused after 7 days and has to be resumed from the dashboard | one free account |
| Turso (SQLite over HTTPS) | 100 databases, 5 GB, 500M rows read/month | Yes, but the app would need a different driver and a rewrite of every query | one free account, more code |
| Render / Railway Postgres | free Postgres on Render expires; Railway is no longer free | - | - |
| Stay on SQLite | no account | No: every restart wipes it | nothing |

Turso is the closest drop-in replacement for SQLite in principle, but the app
would have to speak its HTTP protocol instead of `sqlite3`, and every query in
`database.py` would change. Postgres keeps the SQL, and every hosted Postgres
speaks the same connection string, so the provider can be swapped later without
touching the code.

## Recommendation

**Neon free Postgres, with the photos inside it, plus a free uptime pinger.**

* It is the only free database in the table that never pauses for inactivity,
  which is exactly the failure the team hit.
* It needs one free account and no card, and the free allowance is far beyond a
  student demo: 1 GB holds thousands of shrunk photos, and 100 CU-hours is
  roughly 400 hours of a small always-on server per month.
* Nothing else in the app changes.

The pinger is separate and optional: a free service that requests the app's URL
every 30-60 minutes keeps it awake so nobody has to press the wake button.

## Setup, step by step

### 1. Create the database (about 5 minutes, on your own account)

1. Open <https://neon.com> and sign up (GitHub or email; no card).
2. Create a project: name `matab`, region **AWS eu-central-1 (Frankfurt)** -
   the closest to Egypt - and the default Postgres version.
3. On the project dashboard press **Connect** and copy the **connection
   string**. It looks like:

   ```
   postgresql://neondb_owner:XXXXXXXX@ep-cool-name-123456.eu-central-1.aws.neon.tech/neondb?sslmode=require
   ```

   That string is a password. Do not paste it into GitHub, a chat, or a commit.

### 2. Give it to the app

1. Open <https://share.streamlit.io>, pick the Matab app, then
   **Settings -> Secrets**.
2. Add this line and save:

   ```toml
   MATAB_DATABASE_URL = "postgresql://...the string you copied..."
   ```

3. Streamlit reboots the app on save. Open the app, then the Specialists page:
   the card **"Where reports are kept"** must name the Neon host instead of
   saying it is a file inside the app.

### 3. Check that it really survives

1. Send one test report from the citizen page.
2. In Streamlit Cloud: **Manage app -> Reboot**.
3. Open the Specialists page again. The report is still there, with its photo
   on the report page. That is the whole point: the container was replaced and
   the data was not.

### 4. Keep the app awake (optional, free)

* **cron-job.org** (free account) or **UptimeRobot** (free plan): create a
  monitor that requests `https://matabb.streamlit.app` every 30 minutes.
* No new account: a GitHub Actions workflow on a schedule (`.github/workflows/`)
  can `curl` the URL every 30 minutes. Scheduled workflows on a public
  repository are free, but GitHub disables schedules after 60 days without
  repository activity, so it needs the odd commit to keep running.

Either way, this only saves the wake-up wait. With Neon, the data survives
whether or not the app is awake.

## What it costs

Zero. Every service above has a free tier with no card. What happens if a free
limit is reached, so nobody is surprised:

| Limit | What happens |
| --- | --- |
| Neon storage over 1 GB | writes that would grow the database fail until space is freed; nothing is deleted |
| Neon compute over 100 CU-hours in a month | the database is suspended until the next month |
| Neon idle | compute sleeps after 5 minutes; the next query wakes it in well under a second |
| Streamlit Cloud | the app sleeps after about 12 hours without visitors |

## If the team later wants a different provider

Any Postgres works: Supabase, Render, Railway, a university server. Create the
database, copy its connection string, replace the secret. The app creates its
tables on first connect. Supabase is fine as long as someone opens the app at
least once a week, or its free project is paused.

## Reading the data outside the app

The connection string works with any Postgres client, so `psql "$URL"` or
`pg_dump "$URL" > matab-backup.sql` takes a backup. There is no export button in
the app yet; if the team needs one, a CSV download of the reports table is a
small addition.
