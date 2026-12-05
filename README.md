# Amazon Opportunity Intelligence

A research tool for finding beginner-friendly products to source in India and sell on Amazon.in.
Phases 1 (foundation), 2 (product research), 3 (analytics and scoring), 4 (profitability), 5 (AI with Claude) and 6 (suppliers) of the 9-phase plan in the project brief are done.

> **About the data.** Until you add a Keepa API key or import a file, the app shows **simulated demo
> products** (ASINs starting `DEMO`, titles ending "(simulated)", an amber "Simulated" badge everywhere).
> They are not real Amazon listings. Sales volumes are never invented: a demand figure appears only
> when a provider supplies one, with its source.

## What's new in Phase 6 (suppliers)

| Area | What you get |
|---|---|
| Supplier database | Suppliers page: name, company, website, city/state (Mumbai, Thane, Navi Mumbai, Pune, Ahmedabad, Surat, Rajkot, Delhi, Jaipur, Bengaluru, Chennai as presets), categories, contact details (only as published or given, with where they came from), GSTIN, catalogue, GST invoice / custom packaging / private label, your 1-5 quality, communication and reliability ratings, last contacted, notes |
| Supplier search | Directory links (IndiaMART, TradeIndia, Udaan, manufacturer sites) open in your own browser. Optional in-app web results through the **Brave Search API** (`BRAVE_SEARCH_API_KEY`; Brave's monthly $5 credit covers about 1,000 searches), each saveable as a lead. Nothing is scraped |
| Quotes and comparison | Quotes per supplier and product (price excl. GST, GST %, MOQ, freight, sample price, delivery days, invoice, packaging, validity, where it came from). Each product page compares its quotes on the brief's 8 criteria (price, MOQ, quality, communication, delivery, invoice, packaging, reliability), shows landed cost, % of selling price, first-order cash vs budget and the margin from the profit calculator. "Use costs" saves a profit calculation from a quote, which the score then uses |
| Verification workflow | A checklist per supplier: GSTIN active and matching (with an offline GSTIN format and check-digit test), address confirmed, price/MOQ in writing, GST invoice, sample checked (required), plus references and a trial order (optional). A supplier is **verified only when every required check is ticked**; unticking one, or changing the GSTIN, takes it back out |
| Import | CSV/Excel supplier sheets, optional quote columns and ASIN per row. Everyone imports as a lead; a "verified" column is ignored |
| Score | Supplier availability (5 pts, score v3): a verified supplier's quote for the product = 5, a verified supplier in the category = 4, unverified quotes or leads = 3 (provisional), nothing = by product type, max 3. "Unverified supplier" risk and the confidence deduction go away once a verified supplier exists |

Demo mode adds three suppliers marked "(simulated)" with quotes on two demo products, so the comparison has something to show. They have no contact details, cannot be verified and only count towards simulated products.

## What's new in Phase 5 (AI with Claude)

AI is **off until you add `ANTHROPIC_API_KEY`** to `backend/.env`. With no key every AI button is disabled and
nothing AI-generated is shown anywhere; the app never shows placeholder or invented AI output.

| Area | What you get |
|---|---|
| Review Intelligence | Upload a CSV/Excel of reviews you are allowed to use, with its source and collection date (shown on every result). Claude analyses 1-3 star and 4-5 star reviews separately into themes (complaints, defects, material, packaging, size, durability, installation, missing features, unmet needs, praise). Each theme shows review count, % share, short quotes, a suggested improvement and the commercial advantage |
| AI Assistant | Claude picks **at most 5** products from a shortlist the app builds (passes beginner filters, best scores, max 3 per niche so it isn't just top sellers), explains each pick with the facts, lists risks and next steps, and suggests first-order sizes. The app (not Claude) adds up the cost and checks it against your budget. Investigate / Request sample / Watchlist / Compare / Reject buttons on each pick |
| AI investment report | On every product page: verdict (investigate, request sample, watchlist, reject), strengths, risks with severity and how to reduce them, how to make a better version, what to verify, supplier questions and a cautious first step. "Facts Claude was given" shows exactly what it saw |

### How the AI stays honest
- **Counts are ours, not Claude's.** Claude only says which review IDs fit a theme; the app drops IDs that don't exist, counts them and works out the %. Quotes are checked word-for-word against the review; if a quote doesn't match, the review's own opening is shown instead and marked so.
- **Facts are stored with every answer** (`ai_runs` table), split into observed data, estimates and AI opinion, and every AI block is labelled "AI opinion ... can be wrong", with a stronger warning on simulated data.
- AI themes are **not** fed into the opportunity score, so the score stays deterministic.
- Model `claude-opus-5-5` by default (`AI_MODEL`, `AI_EFFORT` in `.env`). Requests use structured outputs and Anthropic's server-side fallback if a request is declined; refusals, rate limits and bad keys show a plain message.

## What's new in Phase 4 (profitability)

| Area | What you get |
|---|---|
| Profit calculator | Every input from the brief: price incl. GST, product GST, purchase cost and supplier GST, transport, packaging, labelling, referral/closing/fulfilment/storage fees (each can be overridden), ads per order, returns and damage allowances, other costs. Outputs: landed cost, Amazon fees, variable cost, contribution per unit, contribution margin, monthly revenue and contribution, break-even price, units to pay back launch costs, return on inventory, cash needed (working capital vs budget) and break-even ACoS |
| Channels and scenarios | FBA vs Easy Ship vs Self Ship side by side, and conservative / expected / optimistic cases with the assumptions spelt out |
| GST | Product GST is taken out of the price first; input tax credit is a switch (on = GST on stock and fees comes back; off = it is a cost); GST TCS and TDS are shown as cash held, not costs. Contribution is never called taxable profit |
| Amazon Fees page | The fee schedule is editable data with sources and dates. Starter values include the 16 March 2026 zero referral fee under ₹1,000 and the 7 September 2026 closing-fee rise, but they come from third-party summaries, so every result says "estimates" until you check them in Seller Central and click "mark verified" |
| Score v2 | Profit margin potential now comes from the calculator: your saved costs can earn the full 20 points; with assumed costs (purchase at 30% of price) it is provisional and capped at 14; outside your price range it is capped at 6. "Low profit margin" is a new risk flag. Scores recalculate once automatically after upgrading |

## What Phase 3 added

| Area | What you get |
|---|---|
| Opportunity score | 0–100 from the brief's fixed weights (demand 25, growth 15, competition 15, margin 20, reviews 10, suppliers 5, shipping risk 5, seasonality 5). Every part shows its points and a plain-English reason. Deterministic code, not AI. Version-stamped; history kept when it changes |
| Confidence | A separate 0–100 number with every deduction listed: missing data, short history, few competitors, imported or simulated data, and the provisional parts. Simulated data is capped at 20 |
| Classes and risk flags | Excellent / Strong / Moderate / Weak / Avoid for now, plus the brief's risk flags (insufficient history, highly competitive, excess weight, return risk, seasonal, restricted, unverified supplier, incomplete fee data) |
| Competitor intelligence | For each product, against the tracked listings in its subcategory (or whole category if fewer than 3): competitor count, established competitors, average and median price, price distribution, average rating and reviews, top-3 review share, top brand share, new listings in 6 months. Difficulty LOW / MODERATE / HIGH / VERY HIGH with every point explained, and the openings found. "Fetch competitors" pulls the category's best sellers. Competitors page lists shortlisted products |
| Demand trends | Rank, price and review movement over 24 hours, 7, 30, 90 and 180 days; rank steadiness; new reviews per month; seasonality once 12 months of history exist |
| Hot Products | The brief's 8 lists (trending, bestselling, fast-growing, emerging, high demand, seasonal, falling prices, weakening demand) with period filters and previous/current rank, movement, price then/now and review growth |
| Search interest | Import Google Trends CSV exports (Data Sources), link a phrase to a product; rising or falling interest feeds the growth score |
| Everywhere | Score and competition columns, "Highest score" sort, min score and competition filters, dashboard "Top opportunities" |

### How the score stays honest
- **Missing data earns no points.** A product with no rank gets 0 of 25 for demand, not an estimate.
- **Trends need 3+ readings** in a period; each end of the period is the median of up to 3 readings, so one odd reading can't create a trend. Lower rank = better is handled throughout.
- **Low reviews ≠ low competition.** Many sellers or very strong competitor ranks still add difficulty points.
- **Provisional parts are capped**: profit margin uses assumed costs until you save your own (max 14 of 20),
  and supplier availability is by product type only until you save suppliers (max 3 of 5, and only 5 once a verified supplier has quoted). Both lower confidence.
- Scores recalculate automatically after every search, refresh, import, profile change or keyword link.

## What Phase 2 added

| Area | What you get |
|---|---|
| Three ways to search | **Best sellers** (the 8 starting categories, or any category/subcategory you pick), **Product finder** (Keepa's finder: price range, rank better than X, max reviews, min rating, max sellers, max weight, title words) and **Keyword search** |
| Category Explorer | Browse the Amazon.in category tree level by level (loaded from Keepa on demand), see how many products you track in each, and pull the best sellers of any subcategory in one click |
| Refresh tracked products | Takes a new reading of products you already track (oldest first), so price and rank history builds up over time. Also on each product page ("Take new reading") |
| Your decision on each product | Investigate, Request sample, Add to watchlist, Reject, plus free-text notes. Rejected products are hidden unless you ask for them. These only label the product; nothing is bought or listed |
| Compare | Tick up to 4 products and compare them side by side, with the most favourable value in each row highlighted and each product's rank history |
| More filters | Subcategory, Amazon category ID (includes its subcategories), reviews range, minimum rating, longest side, minimum monthly units, data confidence, your decision |
| History | Table view of every observation, and a competing-sellers chart next to rank, price and reviews |
| Keepa token tracking | Every Keepa call is logged with tokens used and left; Data Sources shows use per day |
| Plain-English help | (i) tips explain BSR, rank change, reviews, rating, sellers, confidence, monthly units, the search types and tokens |

## What Phase 1 provides

| Area | What you get |
|---|---|
| Dashboard | Products tracked, how many pass your beginner filters, products by category, risk-flag counts, top candidates by best seller rank, biggest rank improvements, last run |
| Product discovery | Run discovery from Keepa (Amazon.in best-seller lists for the 8 starting categories) or demo data; import CSV/Excel (e.g. Product Opportunity Explorer exports); search, filter (category, price, weight, offers, flag), sort, paginate, export CSV; run history with Keepa token usage |
| Product page | Latest observation, research flags with reasons, data source and confidence, price / rank / review history charts with 30 / 90 / 180-day / all ranges |
| Screening | Default filters from the brief (₹299–₹999, ≤1 kg) plus flags: fragile, electronic, possibly restricted, seasonal, counterfeit-prone, heavy, oversize, high competition, low rating, little history |
| Investment profile | Budget (default ₹75,000), location, price and weight limits, target margin, preferred categories. Saving re-screens every product |
| Data sources page | Status and setup steps for each source |
| Sign-in | Supabase Auth when configured; single-user demo mode when not |
| Storage | PostgreSQL with Alembic migrations; no duplicate products (unique per marketplace + ASIN); every observation kept as history |

The sidebar lists later-phase modules (Hot Products, Competitors, Reviews, Profitability, AI Assistant,
Suppliers, Watchlist, Reports) as greyed-out, labelled with their phase. They are not clickable.

## Project layout

```
backend/                 FastAPI + SQLAlchemy + Alembic (Python 3.12+)
  app/core/              settings, database, auth
  app/models/            database tables
  app/integrations/      data-source adapters: keepa.py, demo.py, file_import.py, registry.py
  app/services/          discovery, screening, trends, competition, scoring, hot lists, search-trend import
  app/api/routes/        HTTP endpoints
  alembic/               migrations
  tests/                 pytest suite (Keepa calls are mocked)
frontend/                Next.js 16 + React 19 + TypeScript + Tailwind 4 + Recharts + Lucide
  src/app/(app)/         dashboard, discovery, hot, competitors, categories, compare, products/[id], sources, settings
  src/components/        app shell, shared pieces, shadcn-style UI components
docker-compose.yml       PostgreSQL, Redis, backend, frontend
```

## Deploy to Vercel

See **[DEPLOY_VERCEL.md](DEPLOY_VERCEL.md)** for step-by-step instructions. Vercel builds straight from this GitHub repository, so each push to `main` redeploys automatically. It sets up two Vercel projects (backend and frontend), a free Neon Postgres database, automatic database setup and password sign-in (`APP_PASSWORD`).

## Run it locally

### Option A: Docker (simplest)

```bash
cp backend/.env.example backend/.env      # add KEEPA_API_KEY later if you have one
docker compose up --build
```

Open http://localhost:3000. API docs: http://localhost:8000/docs.

### Option B: without Docker

Needs Python 3.12+, Node 22+, PostgreSQL 16.

```bash
# database
createuser -P aoi            # password: aoi
createdb -O aoi aoi

# backend
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --port 8000

# frontend (new terminal)
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

Open http://localhost:3000. On first start the backend seeds simulated demo products
(turn off with `SEED_DEMO_DATA=false`).

## Configure API keys

All secrets live in `backend/.env`. The browser never sees them: the frontend calls `/api/*`
and Next.js forwards those calls to the backend.

### Anthropic Claude (AI features)

Create an API key at https://platform.claude.com (API keys) and set `ANTHROPIC_API_KEY=` in `backend/.env`,
then restart the backend. Optional: `AI_MODEL` (default `claude-opus-5-5`) and `AI_EFFORT`
(`low`, `medium` default, `high`). Each review analysis is two Claude calls; recommendations and reports
are one each. Token use is shown on the AI pages.

### Keepa (live Amazon.in data)

1. Buy a Keepa API plan at https://keepa.com/#!api and copy your private API key.
2. In `backend/.env` set `KEEPA_API_KEY=your-key` (keep `KEEPA_DOMAIN_ID=10`, which is amazon.in).
3. Restart the backend. **Data Sources** should show Keepa as *Connected*.
4. On **Category Explorer**, switch the source to *Keepa API* and click *Load category list*, then open
   subcategories as you need them. Or on **Product Discovery**, choose *Keepa API* and run a search.

Token use: product look-ups (with 90-day stats and ratings) are the expensive part; every search
ends with one. Best sellers also costs one request per category; Product finder costs one finder
request; keyword search costs one request per page. Start with *Max products* around 20–50 and watch
*Keepa tokens left* in Recent runs and the usage table on Data Sources. When tokens run out the run is
recorded as failed with the refill time; nothing is lost.

The Keepa adapter (products, best sellers, categories, product finder, keyword search) is covered by
tests against documented response shapes, but it has **not yet been run against a live key**. The first live run is the real check; if a field looks wrong,
tell me which product and I'll adjust the adapter.

### Supabase sign-in (optional)

1. Create a project at https://supabase.com and enable Email auth.
2. `frontend/.env.local`: set `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` (Project Settings → API).
3. `backend/.env`: set `SUPABASE_URL` to the same project URL. The backend verifies tokens with the project's
   public keys. Only projects still on the legacy shared secret need `SUPABASE_JWT_SECRET`.
4. Restart both. Every page then requires sign-in, and each user gets their own investment profile.

With neither set, the app runs as a single local "Demo user" without login. Don't deploy it publicly like that.

### Importing files

**Product Discovery → Import CSV / Excel** accepts `.csv` or `.xlsx` up to 10 MB. Needs an ASIN
column and a title/name column. Recognised optional columns include price, BSR/sales rank, reviews,
rating, offers/sellers, category, subcategory, weight, monthly units, brand, URL and image.
Use this for Product Opportunity Explorer exports from your own Seller Central account.

## Tests

```bash
cd backend && pytest            # uses database aoi_test (create it like aoi), 87 tests
cd frontend && npm run lint && npm run build
```

Backend tests cover: Keepa parsing (paise→₹, Keepa time, rank direction, missing data, no invented demand),
Keepa errors (no key, bad key, quota exhausted, network failure), duplicate prevention across runs and
inside a batch, history storage, not overwriting known values with blanks, screening flags,
CSV/Excel import, every API endpoint, profile re-screening, and auth (401 without/with a bad token,
200 with a valid one). Phase 2 adds: product finder selection units (paise, stars × 10), finder,
subcategory best-seller and keyword flows, category tree loading, token logging (also on failed runs),
refresh adding history without changing a product's category or touching other sources' products,
status/notes and hiding rejected products, every new filter, compare, and category filters that
include subcategories. Phase 3 adds: rank-direction and single-reading rules, spike resistance,
consistency and seasonality, competition levels and reasons (including "low reviews are not low competition"),
live/simulated separation, the score's weights summing to 100, demand extremes, missing data earning nothing
and lowering confidence, the simulated confidence cap, provisional caps, classification boundaries,
Google Trends CSV parsing, and the analysis, hot, competitors, trends and recalculate endpoints. Phase 4 adds: zero referral below
₹1,000 and the full rate on the whole price at ₹1,000, closing and weight slabs, a worked example checked by
hand (₹599 item, ₹180 cost: ₹170.35 contribution, 33.6%), break-even price, ITC on/off, channels and
scenarios, fee overrides, fee schedule validation/verify/reset, and saved costs changing the score.
Phase 5 adds (with a fake Claude client, no real calls): flexible review-file parsing, upload counts,
AI switched off without a key, invented review IDs and quotes being dropped or replaced, our own counts and
percentages, refusals reported rather than faked, at most 5 valid picks with budget totals computed by the
app, the per-niche shortlist cap, and investment reports carrying simulated-data and assumed-cost labels.
Phase 6 adds: GSTIN check digits, leads never becoming verified without every required check (and dropping back when one is
unticked or the GSTIN changes), quote landed cost, MOQ cash and criteria scores with unknowns left unscored, using a
quote's costs in the profit calculator, supplier CSV import ignoring verification columns, Brave Search with a mocked
API, and simulated suppliers counting only towards simulated products.

## Engineering decisions

- **Discovery runs synchronously** in Phase 1 (a request runs it and returns the result). Phase 7
  moves this to Celery + Redis with scheduled daily/weekly scans; Redis is already in docker-compose.
- **Rank change = previous rank − current rank**, so positive means improved (lower BSR is better).
  Charts flip the rank axis so "up" means better.
- **Monthly demand** is filled only from Keepa's record of Amazon's own "X+ bought in past month"
  badge, or from an imported file's units column. It is labelled with its source. It is a lower bound,
  not a sales estimate.
- **Confidence** (low/medium/high) depends on whether price, rank and reviews were all observed and
  how much rank history exists. Demo data is always low confidence.
- **Flags are heuristics** (keywords and thresholds), shown with reasons, not verdicts.
  Fragile, electronic, possibly restricted, counterfeit-prone, out of price range and too heavy fail the
  beginner filter; the others are warnings.
- **Refresh** picks the products updated longest ago first, so repeated refreshes rotate through
  everything within your token budget. Rejected products are never refreshed. A refresh never changes
  the category a product was discovered under.
- **Category tree** is stored level by level as you open it, so you only spend tokens on the parts you
  browse. Category filters include every stored subcategory.
- **Decisions are labels only.** The brief's actions (investigate, request sample, watchlist, compare,
  reject) are recorded with a timestamp in the audit log. Watchlist alerts arrive in Phase 7.
- **shadcn/ui**: components are written in the shadcn style (Tailwind + class-variance-authority) inside
  `src/components/ui` rather than generated by the CLI, so there is nothing extra to install.

## Deploying (outline; full guide comes in Phase 9)

- Frontend → Vercel: set `BACKEND_URL` (your backend's public URL) and the Supabase public variables.
- Backend → Render (Docker): set `DATABASE_URL`, `CORS_ORIGINS`, `KEEPA_API_KEY`, `SUPABASE_URL`.
  The container runs migrations on start.
- Database → Render PostgreSQL, Supabase Postgres, or any managed PostgreSQL.

## Running costs (rough, to be refined in a later phase)

- Keepa API: the main cost. Plans are priced by tokens per minute; check https://keepa.com/#!api for current prices.
- Hosting: free tiers of Vercel, Render and Supabase are enough to try it; a small always-on setup is
  typically a modest monthly amount.
- Claude API: pay per use (Claude Opus 5.5 lists at $4 per million input tokens and $20 per million output tokens). Cost grows with how many reviews or products are sent; the AI pages show tokens used so far. Check https://platform.claude.com for current prices.

## Roadmap

| Phase | Adds |
|---|---|
| 1 ✅ | Foundation, product database, discovery, Keepa, demo data, profile |
| 2 ✅ | Category explorer, product finder, keyword search, refresh/history, decisions and notes, compare, token tracking |
| 3 ✅ | Opportunity score + confidence, competitor intelligence, demand trends, hot products, search interest |
| 4 ✅ | Profitability: Amazon.in fees, GST, FBA / Easy Ship / Self Ship comparison, scenarios |
| 5 ✅ | AI: review intelligence, recommendation assistant, investment reports (Claude API) |
| 6 | Indian supplier finder, quotations, verification |
| 7 | Automation: Celery scheduled scans, watchlist, alerts, email |
| 8 | Reports: PDF, Excel, weekly |
| 9 | Hardening, security checks, deployment guides |
