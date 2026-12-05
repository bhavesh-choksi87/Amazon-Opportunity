# Deploying to Vercel from GitHub

The code lives in the GitHub repository **bhavesh-choksi87/Amazon-Opportunity**. Vercel builds straight from it, so every push to `main` redeploys the app by itself. You don't need to install anything on your computer.

The app goes on Vercel as **two projects** made from the same repository, plus a **free Neon Postgres database**:

| Part | Vercel project | Root Directory | What it is |
|---|---|---|---|
| Backend | `aoi-backend` | `backend` | The FastAPI API. Vercel finds `app/main.py` by itself |
| Frontend | `aoi-frontend` | `frontend` | The Next.js website. It forwards `/api/*` to the backend, so your keys never reach the browser |
| Database | Neon, added inside the backend project | | Postgres. Tables are created automatically the first time the backend starts |

Both projects run in Singapore (`sin1`, set in each folder's `vercel.json`), the nearest Vercel region to Mumbai.

**Time needed:** about 15-20 minutes the first time.

---

## Before you start

1. **A Vercel account.** Sign up free at https://vercel.com/signup. Choosing **Continue with GitHub** is easiest.
2. **A password for the app.** Choose a long one. Anyone with the website address and this password can use the app and spend your Keepa and Claude credits.

## Step 1: create the backend project

1. Open https://vercel.com/new.
2. Under **Import Git Repository**, find **Amazon-Opportunity** and click **Import**.
   - If it isn't listed, click **Adjust GitHub App Permissions** (or **Install**), choose your account, and allow Vercel access to the **Amazon-Opportunity** repository. Then come back to the list.
3. On the setup screen:
   - **Project Name:** `aoi-backend`
   - **Root Directory:** click **Edit**, choose the `backend` folder, click **Continue**.
   - **Framework Preset:** it should say **FastAPI**. Leave the build settings as they are.
4. Open **Environment Variables** on the same screen and add these:

| Name | Value | Needed? |
|---|---|---|
| `APP_PASSWORD` | The password you chose | **Yes.** Without it the site is open to anyone |
| `APP_SECRET` | Any long random text, e.g. 40 mixed letters and numbers | Recommended. Changing it later signs everyone out |
| `ANTHROPIC_API_KEY` | Your Claude API key from https://platform.claude.com | Optional. AI features stay off without it |
| `KEEPA_API_KEY` | Your Keepa key | Optional. The app shows simulated demo products without it |
| `SP_API_CLIENT_ID`, `SP_API_CLIENT_SECRET`, `SP_API_REFRESH_TOKEN` | Your Amazon SP-API app keys | Optional. Free live Amazon.in data once you are a seller; see [SP_API_SETUP.md](SP_API_SETUP.md) |
| `SEED_DEMO_DATA` | `true` to load the demo products, `false` to start empty | Optional (default `true`) |

5. Click **Deploy**. This first deploy may show errors because there is no database yet. That's expected; carry on with Step 2.

## Step 2: add the database (Neon)

1. Open the **aoi-backend** project in https://vercel.com/dashboard.
2. Open the **Storage** tab and click **Create Database**. Choose **Neon** (Serverless Postgres). If you don't see Storage, install Neon from https://vercel.com/marketplace/neon and choose **aoi-backend** when it asks which project.
3. Choose the **free plan** and the region **Singapore (aws-ap-southeast-1)**.
4. Connect it to the project for **Production, Preview and Development**.

Neon adds `DATABASE_URL` and `DATABASE_URL_UNPOOLED` to the project for you, so you don't type any database address.

## Step 3: redeploy the backend and check it

1. In **aoi-backend**, open the **Deployments** tab. On the newest deployment click the **⋯** menu, then **Redeploy**, and confirm.
2. When it finishes, open the **Overview** tab and copy the address under **Domains**, for example `https://aoi-backend.vercel.app`.
3. Open `https://<that-address>/api/health`. It should show `{"status":"ok"}`. The first start creates the database tables and loads the demo data, so allow up to a minute.

## Step 4: create the frontend project

1. Open https://vercel.com/new again and **Import** the same **Amazon-Opportunity** repository.
2. On the setup screen:
   - **Project Name:** `aoi-frontend`
   - **Root Directory:** click **Edit** and choose the `frontend` folder.
   - **Framework Preset:** it should say **Next.js**. Leave the build settings as they are.
3. Under **Environment Variables** add one:
   - `BACKEND_URL` = the backend address from Step 3, with no slash at the end, e.g. `https://aoi-backend.vercel.app`
4. Click **Deploy**.

Open the frontend's address (under **Domains**, e.g. `https://aoi-frontend.vercel.app`) and sign in with your `APP_PASSWORD`. That's the address to bookmark.

## Updating later

Nothing to do by hand. Each new version is pushed to `main` on GitHub, and Vercel rebuilds both projects within a few minutes. Database changes are applied automatically when the new backend starts. You can watch progress in each project's **Deployments** tab.

After changing a setting under **Settings → Environment Variables**, redeploy that project (Deployments → **⋯** → **Redeploy**) so it takes effect.

---

## Good to know

- **Limits on Vercel**
  - Uploads (review files, product imports) can be at most about **4 MB**.
  - Any single action can run for at most **5 minutes** on the free plan. AI analyses normally take under a minute or two.
  - Keep Keepa discovery runs modest (for example up to 100 products at a time).
- **Database sleeps when idle.** The free Neon database pauses after a few minutes without use, so the first click after a quiet spell can take a second or two longer.
- **Scheduled scans (Phase 7)** will use Vercel Cron Jobs when they are built. Nothing extra is needed now. The Redis listed in the original brief isn't needed for anything that exists yet.
- **Costs**
  - The **Vercel Hobby** plan is free with monthly usage limits. A one-person research tool should fit within them.
  - Vercel's fair-use rules expect commercial projects to be on **Pro** ($20 a month including $20 of usage credit). Check https://vercel.com/pricing and decide what fits your situation.
  - The **Neon free plan** includes 1 GB of storage per project.
  - Keepa and the Claude API bill you separately. Amazon's SP-API is free for sellers (see [SP_API_SETUP.md](SP_API_SETUP.md)).
- **Your keys stay on the server.** All keys live in the backend project's settings. The browser only ever talks to the frontend, which passes requests on to the backend.
- **The backend address is public, but locked.** Anyone can reach it, but every request apart from `/api/health` and the sign-in page needs your password.

## If something goes wrong

| What you see | What to do |
|---|---|
| Frontend says "The backend could not be reached. Check BACKEND_URL." | Check that `BACKEND_URL` in **aoi-frontend** is the exact backend address with no slash at the end, then redeploy **aoi-frontend** |
| `/api/health` shows an error, or pages fail with "500" | Open **aoi-backend → Logs**. "connection refused" or "localhost" means the Neon database isn't connected to the project (Step 3). Connect it, then redeploy **aoi-backend** |
| "Wrong password" | Check `APP_PASSWORD` in **aoi-backend**. After changing it, redeploy **aoi-backend** |
| AI buttons are greyed out | Add `ANTHROPIC_API_KEY` to **aoi-backend**, then redeploy the backend |
| A build fails or builds the wrong part | In that project open **Settings → Build and Deployment** and check **Root Directory** is `backend` (aoi-backend) or `frontend` (aoi-frontend) |
| The repository isn't listed when importing | On https://vercel.com/new click **Adjust GitHub App Permissions** and give Vercel access to **Amazon-Opportunity** |
| Upload fails with "Request Entity Too Large" | The file is over about 4 MB. Split it into smaller files |

Vercel's own guides: [FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi), [importing from Git](https://vercel.com/docs/git), [monorepos and Root Directory](https://vercel.com/docs/monorepos), [Neon on Vercel](https://neon.com/docs/guides/vercel-native-integration).
