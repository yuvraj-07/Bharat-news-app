# Bharat News (Python / Django 5.2)

**Bharat News** is a modern, bilingual (English + हिन्दी), near-real-time digital news portal, automated news aggregator, and REST API platform—migrated from our original PHP/MySQL college mini-project into **Python + Django 5.2 + Django REST Framework + HTMX** and designed for both web readers and a future **Java Android app**.

> Full technical & product specifications live in [docs/SRS.md](docs/SRS.md) and [docs/PRD.md](docs/PRD.md).

---

## What's Included (v2.2)

### 1. Bilingual Editorial Web Portal (`/` & `/lang/<en|hi>/`)
- **Modern Newspaper Layout:** `Newsreader` serif headlines + `Plus Jakarta Sans` UI, 2-column **Top Stories** Hero + **Trending & Top Picks** rail, uniform 3-column **Latest News** grid, **Explore by Category** spotlights, slide-over mobile drawer, non-overlapping collapsible mobile search bar, and a 4-column accessible footer.
- **English ↔ Hindi (`EN | हिं`) Bilingual Support:** Persistent cookie-based switcher localizing navigation, section labels, breaking ticker, Briefs, article pages, REST API (`?lang=hi`), and pre-translated database-cached Hindi stories (`title_hi`, `excerpt_hi`, `brief_summary_hi`, `content_hi`) with background warmup on sync/publish, batched keep-alive translation, and Control Room overrides so switching languages & categories never blocks rendering.
- **Reader Comfort, Performance & Accessibility:** Icon-only Sun/Moon **Light / Dark Mode**, Reading Progress bar, `A-` / `A+` font size controls, distraction-free **Deep Read Mode**, instant HTMX category/filter/Briefs navigation, `GZipMiddleware`, hero LCP preloading across Home/Categories/Briefs, `/rss/`, `/sitemap.xml`, and `/favicon.ico`.

### 2. Standout Features Beyond Basic News Sites
- **⚡ 60-Second Briefs Mode (`/briefs/`):** Inshorts-style digest cards with keyboard (`↑` / `↓`) & mobile touch-swipe navigation, `✓ Multi-Source Only` filtering, and expandable outlet comparisons.
- **🔊 Bilingual Audio News Player (`en-IN` & `hi-IN`):** Persistent floating dock using browser Web Speech (`en-IN` / `hi-IN` auto-matched to the active story language) for single-article listening and continuous **Briefing Queue** playlists (`1.0x`, `1.25x`, `1.5x`).
- **⚖ Multi-Source Coverage Comparison:** Automatic headline clustering (`StoryCluster`) links overlapping stories from independent outlets (*The Hindu*, *NDTV*, *Times of India*, *BBC News*, and manual desk) and displays a **How Other Outlets Are Covering This** panel.
- **✓ Credibility & AI Fact-Check Runway:** `0–100` Trust Score, corroboration check, and headline sensationalism detector (`verification_status`, `credibility_score`, `fact_check_notes`, `checked_at`) ready for Phase 2 LLM/RAG fake-news verification.

### 3. Near-Real-Time Automated News Sync (`apps.ingestion`)
- **Hybrid Concurrent Ingestion:** Active immediately with **9 curated Indian & World RSS feeds (`feedparser`)** fetched concurrently with HTTP **`ETag` / `Last-Modified` (`304 Not Modified`)** support, plus pre-wired **NewsData.io** and **GNews.io** adapters via `.env`.
- **Stale-While-Revalidate + Live Refresh Prompt:** Page visits automatically trigger non-blocking cache-locked background refreshes when the wire ages (`AUTO_SYNC_INTERVAL_SECONDS=900` default), backed by `/freshness/` JSON polling that surfaces a **Fresh stories arrived** banner cleanly without interrupting reading.
- **15-Minute Scheduling & Deduplication:** `.github/workflows/sync_news.yml` triggers `POST /internal/sync-news/` every 15 minutes (`*/15 * * * *`), deduplicates by URL/title, auto-publishes, logs runs in `SyncLog`, and auto-clusters stories.

### 4. Unified Admin Control Room (`/control-room/`)
- Rate-limited staff login, shared sidebar across every admin view, searchable/filterable article table, rich-text editor (`nh3` XSS-sanitized + optional Hindi overrides & stale-Hindi auto-invalidation), Pillow WebP image optimization, Draft Preview (`?preview=1`), immutable slugs, protected `General` category, Staff Account creation, Theme & Branding settings, and **Daily News Sync Monitor**.

### 5. Public Bilingual JSON REST API (`/api/v1/` & Staff-Only `/api/docs/`)
- Rate-limited (`60/min` per IP), open-CORS DRF endpoints (`/api/v1/news/?lang=hi`, `/api/v1/news/<slug_or_id>/?lang=hi`, `/api/v1/categories/?lang=hi`, `/api/v1/settings/`) exposing `brief_summary`, `brief_summary_hi`, `title_hi`, `sources_count`, `related_coverage`, and `verification_status` / `credibility_score` fields for your future **Java Android** client, plus staff-only Swagger UI (`/api/docs/`) hidden from public reader pages.

---

## Quick Local Setup (Windows PowerShell)

```powershell
git clone https://github.com/yuvraj-07/Bharat-news-app.git
cd Bharat-news-app
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py fetch_news
python manage.py cluster_articles
python manage.py translate_articles
python manage.py collectstatic --noinput
python manage.py runserver
```

### Key URLs
- **Public Portal:** `http://127.0.0.1:8000/` (and `/lang/hi/` or `?lang=hi` for Hindi)
- **Freshness Status:** `http://127.0.0.1:8000/freshness/`
- **60-Second Briefs:** `http://127.0.0.1:8000/briefs/`
- **Control Room:** `http://127.0.0.1:8000/control-room/`
- **API Swagger Docs (Staff Only):** `http://127.0.0.1:8000/api/docs/`
- **RSS Feed / Sitemap:** `http://127.0.0.1:8000/rss/` and `http://127.0.0.1:8000/sitemap.xml`

---

## Useful Management & Test Commands

```powershell
python manage.py fetch_news --provider all   # Sync RSS (ETag) + configured News APIs
python manage.py cluster_articles            # Re-cluster & recompute Trust Scores
python manage.py translate_articles          # Pre-translate published articles into Hindi cache
python manage.py test -v 2                   # Run full 38-test automated suite
```

---

## Enabling Optional External News APIs, Gemini Translation & Production DB

RSS feeds and bilingual Hindi translation work immediately with zero paid API keys. To optionally enable **Gemini translation**, **NewsData.io**, **GNews.io**, or **PostgreSQL**, update `.env`:

```env
GEMINI_API_KEY=your_gemini_key_here
NEWSDATA_API_KEY=your_key_here
GNEWS_API_KEY=your_key_here
DATABASE_URL=postgres://user:password@host:5432/bharat_news
DJANGO_DEBUG=False
```

---

## Deploying to Vercel (Python WSGI + Neon Postgres)

The repository includes [vercel.json](vercel.json), [pyproject.toml](pyproject.toml) (`config.wsgi:application` entrypoint), and [.vercelignore](.vercelignore):

1. Import `yuvraj-07/Bharat-news-app` in Vercel and attach **Neon Postgres** from **Storage / Marketplace** (`DATABASE_URL` is auto-injected).
2. Set Vercel Environment Variables: `DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY` (32+ chars), `DJANGO_ALLOWED_HOSTS=.vercel.app`, `SYNC_SECRET`, `AUTO_SYNC_ON_REQUEST=False`, `ALLOW_BACKGROUND_THREADS=False` (plus optional `GEMINI_API_KEY`).
3. Deploy cleanly (`python manage.py collectstatic --noinput` runs automatically during build), then run once against your Postgres `DATABASE_URL`:
   ```powershell
   python manage.py migrate
   python manage.py createsuperuser
   python manage.py fetch_news
   python manage.py translate_articles --limit 300
   ```
4. Add `BHARAT_NEWS_SYNC_URL` (`https://<your-app>.vercel.app/internal/sync-news/`) and `BHARAT_NEWS_SYNC_SECRET` to GitHub Repository Secrets for the 15-minute sync workflow.

---

## Legacy Reference
Migrated from the original PHP 8 / MySQL college mini-project v1.0 baseline (`htdocs/`) for clean ORM, security, mobile UX, bilingual reading/audio, and API extensibility.
