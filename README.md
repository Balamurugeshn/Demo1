# Eden · Personal travel planner

Eden turns a conversation into a day-by-day road trip plan. Tell Eden where you are starting, where you want to go, your dates, group size, vehicle and budget. You can discuss changes, reopen chats, review saved trips and download a plan as a text file. The coordinator supports English, Tamil and Tanglish.

**First time here?** Follow steps 1–6 for a working local app with email and password. Add Google Sign-In and web research in steps 7–8. Follow steps 9–11 to put your own copy online. You do not need the original developer’s accounts, database or keys.

[Local setup](#1-get-the-code-and-tools) · [Neon](#2-create-a-postgresql-database) · [Gemini](#3-create-a-gemini-api-key) · [Backend and JWT](#4-configure-the-backend-and-create-a-jwt-secret) · [Frontend](#5-start-the-frontend) · [Test](#6-test-the-whole-app) · [Google](#7-add-google-sign-in) · [Search](#8-enable-optional-web-research) · [Render](#9-deploy-the-api-to-render) · [Vercel](#10-deploy-the-frontend-to-vercel) · [Go live](#11-connect-and-verify-production) · [Admin](#12-manage-administrators) · [Updates](#13-restart-update-and-test) · [Troubleshooting](#troubleshooting)

## What you need to supply

| Service | What you create | Where it goes |
| --- | --- | --- |
| Neon or your own PostgreSQL server | Database connection URL | Backend only, `DATABASE_URL` |
| Google AI Studio | Gemini API key and an available model ID | Backend only, `GEMINI_API_KEY`, `GEMINI_MODEL_ID` |
| Your computer | Random signing secret | Backend only, `JWT_SECRET` |
| Google Cloud, optional | OAuth **Web application** client ID | Backend `GOOGLE_CLIENT_ID` and frontend `VITE_GOOGLE_CLIENT_ID` |
| Tavily, optional | Search API key | Backend only, `TAVILY_API_KEY` |
| Render, hosted setup only | Public API URL | Frontend `VITE_API_BASE_URL` |
| Vercel, hosted setup only | Public website origin | Backend `CORS_ORIGINS` and Google authorized JavaScript origins |

Hosted providers may offer free allowances. These are managed services with quotas and terms, even when the libraries used to call them are open source. Dashboard deployment needs **no Render or Vercel API token**. Neon’s database URL is enough for Eden. You do not need a Neon management key, Google Maps key, Hugging Face token, local model or GPU.

Check current [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing), [Neon plans](https://neon.com/pricing), [Render free service limits](https://render.com/docs/free), [Vercel Hobby terms](https://vercel.com/docs/plans/hobby) and [Tavily pricing](https://www.tavily.com/pricing) before enabling billing or public traffic. A free allowance can change or run out. Hosting and search are optional for a local demo.

## 1. Get the code and tools

Commands use **Windows PowerShell** unless marked otherwise. Start each new terminal in the repository root, the folder containing both `backend` and `frontend`. Run each block in order. Omit terminal prompts. Replace example names and hosts with your own values.

Install [Git](https://git-scm.com/downloads), [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Node.js LTS with npm](https://nodejs.org/). Python 3.12 or newer is required. This guide uses Python 3.13 and recommends Node 22 LTS or a compatible newer LTS.

```powershell
winget install --id Git.Git -e
winget install --id astral-sh.uv -e
winget install --id OpenJS.NodeJS.LTS -e
```

Reopen the terminal after installation. On macOS/Linux install the same tools from the links above. These commands work on both platforms.

```sh
git --version
uv --version
uv python install 3.13
node --version
npm --version
```

Choose one way to obtain Eden.

- **Clone** for local use. Run the commands below.
- **Fork** for deployment or your own changes. Open [Demo1](https://github.com/Balamurugeshn/Demo1), select **Fork → Create fork** and clone your fork’s HTTPS URL instead. Connect your fork to Render and Vercel.
- **Download ZIP** from **Code → Download ZIP**, extract it and open the extracted folder, usually `Demo1-main`. Skip the clone commands. Git pull and push require a Git checkout. You can still use a fork for hosting.

```sh
git clone https://github.com/Balamurugeshn/Demo1.git
cd Demo1
```

## 2. Create a PostgreSQL database

1. Sign in at the [Neon console](https://console.neon.tech/). Create a project such as `eden-local`. Choose a region close to your backend and a plan you accept.
2. Select the project and branch. Use the default database (often `neondb`) or create `eden` under **Databases**. Choose a role that owns the database or can create and alter tables.
3. Click **Connect**. Confirm the branch, database and role. Turn **connection pooling off** for the direct connection used by this simple setup and Alembic. Copy the PostgreSQL connection string privately.
4. Replace only the leading `postgresql://` with `postgresql+psycopg://` for SQLAlchemy and psycopg 3. Keep the database name, encoded password and all TLS query parameters exactly as supplied. Copy only the URL, without `psql` or surrounding shell quotes.

```text
Before  postgresql://ROLE:PASSWORD@HOST/DATABASE?sslmode=require&channel_binding=require
After   postgresql+psycopg://ROLE:PASSWORD@HOST/DATABASE?sslmode=require&channel_binding=require
```

If constructing a URL manually, percent-encode special characters in the password once (for example, `@` becomes `%40`). Never paste the real connection string into chat, screenshots or source control.

**Local PostgreSQL alternative.** With PostgreSQL running and `psql` installed, connect as your local administrator using `psql -U postgres -d postgres`. Run these lines in psql, entering a new password at the prompt.

```sql
CREATE ROLE eden_app LOGIN;
\password eden_app
CREATE DATABASE eden OWNER eden_app;
\q
```

Use `postgresql+psycopg://eden_app:ENCODED_PASSWORD@localhost:5432/eden` with the actual port. Render cannot access a database at your laptop’s localhost.

## 3. Create a Gemini API key

1. Open [Google AI Studio API keys](https://aistudio.google.com/apikey), sign in and accept any applicable terms.
2. Create or import a Google Cloud project. Choose **Create API key**, select that project and copy the key privately.
3. Check [available Gemini models](https://ai.google.dev/gemini-api/docs/models) and [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) for your project. Choose a model that supports text generation and JSON responses. The repository default is `gemini-2.5-flash`. Replace it if it is unavailable to your account.
4. Set the key and model ID in the next step. The API key powers chat and itinerary generation. A Google login client ID serves a separate purpose.

## 4. Configure the backend and create a JWT secret

**Terminal A**, from the repository root. The copy command preserves an existing file. The dependency install creates `backend/.venv` automatically. Activation is optional.

```powershell
cd backend
uv sync --python 3.13
if (!(Test-Path .env)) { Copy-Item .env.example .env }
uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
notepad .env
```

On macOS/Linux use `test -f .env || cp .env.example .env` for the copy and your preferred editor instead of Notepad. Use the same uv commands.

Paste the generated random string into `JWT_SECRET` and fill in the database URL and Gemini key. Keep one stable secret per environment. Generate a **different** secret for production. The backend requires at least 32 characters. The following illustrates the edited values in [backend/.env](backend/.env.example).

```dotenv
ENVIRONMENT=development
DATABASE_URL=postgresql+psycopg://ROLE:PASSWORD@HOST/DATABASE?sslmode=require
JWT_SECRET=REPLACE_WITH_GENERATED_RANDOM_VALUE
GEMINI_API_KEY=REPLACE_WITH_AI_STUDIO_KEY
GEMINI_MODEL_ID=gemini-2.5-flash
CORS_ORIGINS='["http://localhost:5173","http://127.0.0.1:5173"]'
USER_AGENT="Eden/1.0 (local development)"
GOOGLE_CLIENT_ID=
TAVILY_API_KEY=
GEMINI_WEB_SEARCH_ENABLED=false
```

Save as exactly `.env`, with no `.txt` extension. For public use, set `USER_AGENT` to an identifiable app name and real operator contact or website for map providers. Leave optional keys empty until configured.

**How JWT works.** Eden hashes passwords with Argon2. Successful registration, password login or Google login issues an HS256 bearer token valid for 30 minutes. The browser keeps this access token in memory for API requests. **Keep me signed in for 7 days** is checked by default for both password and Google login. Uncheck it on a shared device for a browser-session cookie and always sign out when finished. The browser can restore sessions after a restart depending on its settings. Eden never stores the password in browser storage.

The frontend sends authentication requests through its same-origin [session function](frontend/api/session.js). Vite serves this endpoint during development and preview. On Vercel, deploy the entire frontend project including the `api/` directory and set `VITE_API_BASE_URL` for the function as well as the build. A static-only copy of `dist/` does not provide this endpoint. The function keeps a separate refresh credential in an HttpOnly, SameSite=Strict cookie (Secure on Vercel). On reload or access-token expiry it requests a fresh access token and current account details from Render. The refresh deadline is fixed at seven days from login. Sign-out removes this browser’s cookie. It does not centrally revoke previously issued tokens on other devices or any copied tokens before their expiry.

You generate the signing secret once. Eden creates each access token. Changing the secret invalidates existing sessions. Never put a signing secret or access token in a Vite variable.

Check settings without printing credentials, create the tables and start the API from `backend/`.

```sh
uv run --env-file .env python -c "import os; from app.config import settings as s; print('DB set', bool(s.database_url), 'Gemini set', bool(s.gemini_api_key), 'JWT length OK', len(os.getenv('JWT_SECRET','')) >= 32, 'Model', s.gemini_model_id)"
uv run --env-file .env alembic upgrade head
uv run --env-file .env alembic current
uv run --env-file .env alembic heads
uv run --env-file .env uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

All three checks should print `True`. They check presence and length only. The current migration revision should match the head. Leave this terminal running. **Keep `--env-file .env`** because authentication and Tavily read the process environment directly. Settings loaded by Pydantic alone do not populate those variables.

Open [API root](http://127.0.0.1:8000/), [API docs](http://127.0.0.1:8000/docs) and [database health](http://127.0.0.1:8000/api/health/database). The database check runs `SELECT 1`. To verify tables, open Neon **SQL Editor**, select the same branch and database, then run the following.

```sql
SELECT current_database(), current_user;
SELECT version_num FROM alembic_version;
SELECT table_name FROM information_schema.tables
WHERE table_schema = 'public' ORDER BY table_name;
```

Expect `account`, `trip`, `itinerary`, `tripresult`, `chatconversation` and `alembic_version`. Alembic manages the schema. VS Code itself does not sync tables to Neon. Each command affects the database selected by that process’s `DATABASE_URL`.

## 5. Start the frontend

**Terminal B**, from the repository root.

```powershell
cd frontend
npm install
if (!(Test-Path .env.local)) { Copy-Item .env.example .env.local }
notepad .env.local
```

On macOS/Linux use `test -f .env.local || cp .env.example .env.local` and your editor. The [frontend template](frontend/.env.example) contains only public settings.

```dotenv
VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_GOOGLE_CLIENT_ID=
```

Use the API origin without `/api`, `/docs` or a trailing slash. Save the file and run the following from `frontend/`.

```sh
npm run build
npm run dev -- --port 5173 --strictPort
```

Open [http://localhost:5173](http://localhost:5173). Restart Vite after changing local variables. Everything beginning with `VITE_` is visible to users. Keep the database URL, JWT secret, Gemini key, Tavily key and OAuth client secret out of the frontend.

## 6. Test the whole app

In a third PowerShell terminal, verify both health endpoints.

```powershell
$api = "http://127.0.0.1:8000"
Invoke-RestMethod "$api/api/health"
Invoke-RestMethod "$api/api/health/database"
```

Expect `healthy` and `connected`. On macOS/Linux use `curl -fsS http://127.0.0.1:8000/api/health` and repeat with `/api/health/database`.

1. Choose **Create account**, enter a name, email and a 12–128 character password. Complete the travel preferences. Use test data while developing.
2. Send a request such as “Plan a solo motorcycle trip from Perungudi, Chennai to Vadapalani, Chennai tomorrow and back. My budget is ₹500. Allow ₹100 for food. My bike gets 40 km/L.”
3. Check the loading indicator, itinerary, budget and download. Try “Use ₹80 for food for the whole trip” and confirm the revision. Verify the overall cap stays ₹500.
4. Open **Chats** to resume the conversation and **My trips** to review saved trips. Log out and back in. A second ordinary account should see only its own data.
5. For manual API testing, use `POST /api/auth/login` in Swagger with your test account. Copy only the returned `access_token` into **Authorize** for HTTP Bearer, then try `GET /api/auth/me`. Outside Swagger send `Authorization: Bearer <access_token>`. Never share tokens or save them in the repository.

## 7. Add Google Sign-In

Email/password works without this section. Google Identity Services sends an ID credential to Eden’s backend for verification.

1. Open [Google Cloud Console](https://console.cloud.google.com/) and select or create a project. Open **Google Auth Platform**. Older consoles show **APIs & Services → OAuth consent screen / Credentials**.
2. Select **Get started** if prompted. Under **Branding**, enter your app name, support email and developer contact. Configure **Audience** as **External** for public Google accounts. Use **Internal** only for an eligible organization-only app.
3. While testing, add the intended Google accounts under **Audience → Test users** as applicable. Use basic sign-in information only. Eden does not require Gmail or Drive access.
4. Go to **Clients → Create client → Web application**. Name it, for example, `Eden local web`. Add each of these **Authorized JavaScript origins** as a separate entry.

   ```text
   http://localhost:5173
   http://127.0.0.1:5173
   ```

5. Save and copy the **Client ID** ending in `.apps.googleusercontent.com`. Eden uses a browser callback. No redirect URI or client secret is needed for this implementation. Do not put the API endpoint under JavaScript origins.
6. Set the same ID in the two files below. Restart both servers using the commands in step 13.

| File | Example entry |
| --- | --- |
| `backend/.env` | `GOOGLE_CLIENT_ID=YOUR_ID.apps.googleusercontent.com` |
| `frontend/.env.local` | `VITE_GOOGLE_CLIENT_ID=YOUR_ID.apps.googleusercontent.com` |

7. Click **Continue with Google** using an account allowed by the consent configuration. Eden intentionally does not automatically link a password account to Google by email. Use a separate test email or your original sign-in method.
8. For production, create a separate web client or add your exact Vercel origin in step 11. For public access, review **Audience → Publish app**, complete any required domain, branding, privacy policy and verification steps, and follow [Google’s setup guide](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid). Publishing OAuth consent is separate from deploying code.

## 8. Enable optional web research

Choose one option in `backend/.env` locally or **Render → Environment** online. Restart or redeploy the API. Check provider pricing, search quotas and applicable attribution requirements before enabling. A Gemini key is still needed for chat and itinerary generation.

- **Off by default.** Leave `TAVILY_API_KEY` blank and `GEMINI_WEB_SEARCH_ENABLED=false`. Weather, map and routing requests still run.
- **Tavily.** Sign in at [Tavily](https://app.tavily.com/), create a key in the API keys dashboard and set `TAVILY_API_KEY`. A nonempty key takes priority over Gemini grounding. Eden uses search excerpts and links for research. It does not treat Tavily snippets as verified numerical fuel or ticket prices.
- **Gemini Google Search.** Remove or clear the Tavily key, set `GEMINI_WEB_SEARCH_ENABLED=true`, and optionally set `GEMINI_WEB_SEARCH_MODEL_ID` to a supported model. It otherwise uses the chat model. Check [grounding support](https://ai.google.dev/gemini-api/docs/google-search) first. Only dated, source-supported prices that pass validation are used.

## 9. Deploy the API to Render

For a hosted copy, use a GitHub repository you control. Push your code without credentials. On GitHub verify that the production branch (normally `main`) contains `backend/pyproject.toml` and `frontend/package.json`. A local ZIP alone cannot trigger GitHub auto-deploys.

1. Create a production Neon project or separate empty database using step 2. Record which database receives production migrations. Keep development tests on a separate database. Generate a fresh production JWT secret using step 4.
2. Sign in to [Render](https://dashboard.render.com/), choose **New → Web Service**, connect GitHub, authorize the repository and select your fork.
3. Choose a service name, region near the database, Python runtime, branch `main` and **Root Directory** `backend`. Select a plan you accept. Use a supported Python 3.13 patch if pinning the runtime. See [Render’s Python version settings](https://render.com/docs/python-version).
4. Enter these commands exactly. The working directory is already `backend`.

**Build command**

```sh
pip install uv && uv sync --no-dev
```

**Start command** for a single service instance

```sh
uv run --no-dev alembic upgrade head && uv run --no-dev uvicorn app.main:app --host 0.0.0.0 --port "$PORT"
```

5. Set the health check path to `/api/health`. In **Environment**, enter each name and value separately. Do not paste surrounding shell quotes. Preserve the double quotes inside the CORS JSON array.

| Render variable | Value |
| --- | --- |
| `ENVIRONMENT` | `production` |
| `DATABASE_URL` | Production Neon direct URL with `postgresql+psycopg://` and TLS parameters |
| `JWT_SECRET` | Fresh secret generated privately, identical across replicas |
| `GEMINI_API_KEY` | Your server-side AI Studio key |
| `GEMINI_MODEL_ID` | Available model ID tested locally |
| `CORS_ORIGINS` | `[]` initially if the site URL is unknown. Replace in step 11 |
| `USER_AGENT` | Your app name, version and real website or contact |
| `GOOGLE_CLIENT_ID` | Optional production Google web client ID |
| `TAVILY_API_KEY`, `GEMINI_WEB_SEARCH_ENABLED`, `GEMINI_WEB_SEARCH_MODEL_ID` | Optional settings from step 8. Omit unused keys |

6. Deploy. Check logs for successful Alembic execution and Uvicorn startup. Copy the public HTTPS origin such as `https://YOUR-API.onrender.com`. Open its `/api/health`, `/api/health/database` and `/docs` paths before moving on. Render supplies `PORT`. No local file is uploaded for these secrets.

The start command applies outstanding migrations on each startup and stops if migration fails. Back up data before schema changes. For multiple instances, run migrations once in a separate release step before rolling out workers. Do not race migrations across replicas.

## 10. Deploy the frontend to Vercel

1. Open [Vercel](https://vercel.com/new), import the same GitHub repository and choose **Vite**.
2. Set **Root Directory** to `frontend`. Use `npm install` for install, `npm run build` for build and `dist` for output. Verify the production branch is `main`.
3. Under **Environment Variables**, set `VITE_API_BASE_URL` to your Render HTTPS origin. Example: `https://YOUR-API.onrender.com`. Do not append `/api`. Add `VITE_GOOGLE_CLIENT_ID` if using Google. Use the **Production** environment for the public site.
4. Deploy. Copy the stable production origin, for example `https://YOUR-SITE.vercel.app`. Use the production domain instead of a temporary preview URL. Frontend values are baked into the build, so redeploy after every Vite variable change.

## 11. Connect and verify production

1. In **Render → Environment**, replace `CORS_ORIGINS` with a JSON array containing your actual frontend origin. Save and redeploy the API.

   ```json
   ["https://YOUR-SITE.vercel.app"]
   ```

2. For Google login, add the same HTTPS frontend origin to the production OAuth web client’s **Authorized JavaScript origins**. Match scheme, host and port exactly. Omit paths, query strings and trailing slashes. Verify the production client ID matches on both hosts. Redeploy any host whose variables changed.
3. For a custom domain, add its exact origin in both places. Authorize preview origins individually only when needed. Eden also allows the two local Vite origins in [main.py](backend/app/main.py). Review that setting before opening a sensitive deployment.
4. Verify the Vercel function at `/api/session` is deployed. Repeat step 6 in a private browser window on the Vercel site. In browser **Network**, ensure calls target your Render origin. Check sign-in, reload the page and verify you remain signed in. Check a real coordinator reply, the completed plan, chat history and download. An HTTP 200 on the streaming endpoint confirms the stream opened. Verify the final plan also arrives.
5. Compare the deployed commit in both dashboards with GitHub `main`. If auto-deploy is off, use **Manual Deploy → Deploy latest commit** on Render and deploy the current production commit on Vercel. A change on an unmerged branch may appear only in a preview.

**Owner checklist before inviting users**

- Verify ownership of the hosting projects, database, OAuth configuration and keys. Configure provider usage alerts and appropriate billing limits. An idle free backend can take time to wake up.
- Publish a privacy notice covering saved chats, travel routes, budgets, preferences and optional allergies, administrator access and external processing. Use only necessary information. Review retention, deletion, backups and who can read logs.
- Verify Google consent status, provider terms and map attribution. Public map and routing endpoints have usage limits. Arrange suitable production capacity before increasing traffic.
- Protect public endpoints with appropriate rate limits and monitoring. The streaming planner allows two simultaneous workflows **per process**. More workers can multiply database and provider usage. This limit is not a global queue or an account abuse control.
- Keep `.env` and `.env.local` private. If a secret leaks, revoke or rotate it at the provider and replace it on affected hosts. Removing a file from the latest commit does not remove past exposure.

## 12. Manage administrators

New accounts start as ordinary users. Only a trusted database owner should grant administrator privileges. Registration by password does not prove ownership of an email address. Confirm the exact account ID and identity before granting access.

1. Sign in once as the intended administrator. Verify the UUID through `GET /api/auth/me` in that session.
2. In Neon SQL Editor, confirm the correct branch and database. Replace `YOUR_VERIFIED_ACCOUNT_UUID` below with the actual UUID. Run the SELECT first and verify exactly one matching row.

```sql
SELECT id, email, role FROM account
WHERE id = 'YOUR_VERIFIED_ACCOUNT_UUID'::uuid;
```

3. Grant the role only after checking the row.

```sql
UPDATE account SET role = 'admin'
WHERE id = 'YOUR_VERIFIED_ACCOUNT_UUID'::uuid AND role = 'user'
RETURNING id, role;
```

4. Sign out and sign in again. Check the admin console and agent flow. An ordinary authenticated user should get HTTP 403 at `GET /api/admin/trips`. Administrators can see user-linked routes, budgets and agent results. Never grant this role to every new account.

To revoke access, run the following for the verified account and sign in again.

```sql
UPDATE account SET role = 'user'
WHERE id = 'YOUR_VERIFIED_ACCOUNT_UUID'::uuid AND role = 'admin'
RETURNING id, role;
```

## 13. Restart, update and test

For daily use, open two terminals at the repository root. Stop either server with Ctrl+C.

**Terminal A**

```sh
cd backend
uv run --env-file .env uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

**Terminal B**

```sh
cd frontend
npm run dev -- --port 5173 --strictPort
```

**Updating a clone.** Stop the servers. If using a fork, sync it from upstream on GitHub first. Check for local edits and save them before switching or pulling. Back up important data, compare the new templates with your private files and confirm the target database before migrating.

```sh
git status -sb
git switch main
git pull --ff-only origin main
git check-ignore backend/.env frontend/.env.local
cd backend
uv sync
uv run --env-file .env alembic current
uv run --env-file .env alembic upgrade head
uv run --env-file .env alembic current
uv run pytest
cd ../frontend
npm install
npm run build
```

For ZIP downloads extract the new version to a fresh folder, privately transfer your environment files, review new settings, and run the commands starting at `cd backend`. A Git pull updates code only. Database changes require migrations. New budget logic applies to newly generated plans. Recalculate older saved estimates if needed.

## How Eden works

| Component | Responsibility |
| --- | --- |
| [React + TypeScript + Vite](frontend/src/App.tsx) | Sign-in, travel preferences, chat history, planning loader, itinerary, budget review and text download |
| [FastAPI](backend/app/api/routes.py) and [auth](backend/app/api/auth.py) | Bearer authentication, account-owned data, admin permissions and server-sent events |
| [Coordinator](backend/app/services/model.py) | Gemini gathers trip details, uses saved preferences and confirms budget revisions |
| [LangGraph](backend/app/agents/graph.py) | Validates the request, checks weather, researches destinations and stops, plans activities and calculates expenses |
| [PostgreSQL](backend/app/models) | SQLModel and psycopg store accounts, chats, trips, itineraries and results. [Alembic](backend/alembic) versions the schema |

**Provider limits and cost assumptions.** Open-Meteo supplies forecasts within its supported window. OpenStreetMap Nominatim and Overpass provide location and attraction data. OSRM handles cars and Valhalla handles motorcycles. The configured public endpoints do not require personal API keys. See [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/) and [OpenStreetMap attribution](https://www.openstreetmap.org/copyright). Shared endpoints can return limited results. Check opening times, routes, fees and allergy suitability directly before travel.

For INR planning, the default daily allowances are ₹350 for food and ₹100 for miscellaneous expenses per traveler. Explicit whole-trip allowances can override them. Fuel uses outbound distance, return and known local travel, divided by mileage and multiplied by price per litre. Mileage defaults to 40 km/L for motorcycles and 12 km/L for cars. Eden uses a supplied fuel price, a supported dated quote or an indicative ₹105/L. A missing road route falls back to a traveler’s one-way estimate, then a rough mapped straight-line distance × 1.3. If distance remains unknown, fuel is excluded from the subtotal. Accommodation and unknown fees can also be excluded. Treat all figures as planning estimates. Use INR for the current India-focused defaults.

### API reference

See [interactive schemas](http://127.0.0.1:8000/docs) with the local backend running. All paths below are relative to the backend origin.

| Access | Method and path |
| --- | --- |
| Public checks | `GET /api/health`, `GET /api/health/database` |
| Travel data | `GET /api/weather`, `GET /api/places`, `GET /api/routes` |
| Sign-in | `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/google` |
| Account | `GET /api/auth/me`, `PUT /api/auth/preferences` |
| Chat | `POST /api/chat/coordinator`, `GET /api/chat/conversations`, `GET /api/chat/conversations/{conversation_id}` |
| Planning | `POST /api/trips/plan`, `POST /api/trips/plan/stream` |
| Saved trips | `GET /api/trips`, `GET /api/trips/{trip_id}`, `DELETE /api/trips/{trip_id}` |
| Administrator | `GET /api/admin/trips` |

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `uv`, `git` or `npm` is missing | Reopen the terminal after installation. If PowerShell blocks `npm.ps1`, use `npm.cmd install` and `npm.cmd run dev`. No virtual environment activation is required. |
| Render cannot find `pyproject.toml` | Set Root Directory to `backend`. Do not create a second Python project. |
| `Authentication is not configured` or auth 503 | Check `JWT_SECRET` length and use `uv run --env-file .env` from `backend`. Google additionally needs `GOOGLE_CLIENT_ID`. Local files do not update Render. |
| Database unavailable or missing psycopg driver | Check the URL prefix, encoded password, TLS parameters, branch and role. Run `uv sync`. Keep Neon credentials server-side. |
| `relation "chatconversation" does not exist` or missing account table | Run Alembic against the same database and branch as the API. Compare `current` to `heads`. Do not drop tables or stamp a revision to skip migrations. |
| Google button missing, origin mismatch or 409 | Check both client IDs and the exact browser origin. Restart Vite or rebuild Vercel. Check test users. A pre-existing password account needs its original login method. |
| `OPTIONS` returns 400 or browser reports CORS | Match the frontend origin in Render’s JSON array, without a path or trailing slash. Restart Render. Verify the frontend points at the intended API. |
| Deployed site calls `127.0.0.1` or `/api/api` | Set Vercel’s production `VITE_API_BASE_URL` to the HTTPS API origin only and rebuild. |
| 401 after working earlier | Check cookies are allowed and both deployments are current. A 401 from the session check before first login is normal. After seven days, sign in again. |
| Gemini 429, busy 503 or upstream 502 | Check model availability, quota and logs. Allow transient demand to ease before retrying. A working health check does not test Gemini. |
| Limited weather, route or attraction data | Check dates and add locality, city and country. Public map services may throttle requests. For missing fuel, supply one-way km, mileage and price per litre in chat. |
| API works locally but production data differs | Compare database host, branch and database name privately. Check deployment commit IDs, migration logs and production environment scopes. |
