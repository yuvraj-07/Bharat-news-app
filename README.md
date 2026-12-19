# Bharat News (Python / Django 5.2)

**Bharat News** is a modern, editorial-grade digital news portal, automated news aggregator, and REST API platform—migrated from our original PHP/MySQL college mini-project into **Python + Django 5.2 + Django REST Framework + HTMX** and designed for both web readers and a future **Java Android app**.

> Full technical & product specifications live in [docs/SRS.md](docs/SRS.md) and [docs/PRD.md](docs/PRD.md).

---

## What's Included (v2.1)

### 1. Editorial Web Portal (`/`)
- **Modern Newspaper Layout:** `Newsreader` serif headlines + `Plus Jakarta Sans` UI, 2-column **Top Stories** Hero + **Trending & Top Picks** rail, uniform 3-column **Latest News** grid, and **Explore by Category** spotlights.
- **Reader Comfort & Modes:** Persistent **Light / Dark Mode**, Reading Progress bar, `A-` / `A+` font size controls, distraction-free **Deep Read Mode**, HTMX instant search & filters (`?verified=1`), animated breaking-news ticker, `/rss/`, and `/sitemap.xml`.
- **Cache-Busted Static Delivery:** Automatic `?v=<mtime>` versioning on CSS/JS assets plus WhiteNoise compression.

### 2. Standout Features Beyond Basic News Sites
- **⚡ 60-Second Briefs Mode (`/briefs/`):** Inshorts-style digest cards with keyboard (`↑` / `↓`) & mobile touch-swipe navigation, `✓ Multi-Source Only` filtering, and expandable outlet comparisons.
- **🔊 Audio News Briefing Player:** Persistent floating dock using browser Web Speech (`en-IN`) for single-article listening and continuous **Play Daily Briefing / Briefing Queue** playlists (`1.0x`, `1.25x`, `1.5x`).
- **⚖ Multi-Source Coverage Comparison:** Automatic headline clustering (`StoryCluster`) links overlapping stories from independent outlets (*The Hindu*, *NDTV*, *Times of India*, *BBC News*, and manual desk) and displays a **How Other Outlets Are Covering This** panel.
- **✓ Credibility & AI Fact-Check Runway:** `0–100` Trust Score, corroboration check, and headline sensationalism detector (`verification_status`, `credibility_score`, `fact_check_notes`, `checked_at`) ready for Phase 2 LLM/AI fake-news verification.

### 3. Automated 6-Hour News Sync (`apps.ingestion`)
- **Hybrid Ingestion:** Active immediately with **9 curated Indian & World RSS feeds (`feedparser`)**—zero API keys needed—plus pre-wired **NewsData.io** and **GNews.io** adapters via `.env`.
- **Deduplication & Auto-Clustering:** Prevents duplicate articles by `source_url` & title, auto-publishes stories, logs runs in `SyncLog`, and runs `cluster_and_score_article()` automatically.
- **Scheduling:** Runs every 6 hours via GitHub Actions (`.github/workflows/sync_news.yml` → `POST /internal/sync-news/` with `X-Sync-Secret`) or manually via Control Room / CLI.

### 4. Unified Admin Control Room (`/control-room/`)
- Rate-limited staff login, shared sidebar across every admin view, searchable/filterable article table, rich-text editor (`nh3` XSS-sanitized), Pillow WebP image optimization, Draft Preview (`?preview=1`), immutable slugs, protected `General` category, Staff Account creation, Theme & Branding settings, and **Daily News Sync Monitor**.

### 5. Public JSON REST API (`/api/v1/` & `/api/docs/`)
- Open-CORS DRF endpoints (`/api/v1/news/`, `/api/v1/news/<slug_or_id>/`, `/api/v1/categories/`, `/api/v1/settings/`) exposing `brief_summary`, `sources_count`, `related_coverage`, and `verification_status` / `credibility_score` fields + interactive Swagger UI (`/api/docs/`) for your future **Java Android** client.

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
python manage.py collectstatic --noinput
python manage.py runserver
```

### Key URLs
- **Public Portal:** `http://127.0.0.1:8000/`
- **60-Second Briefs:** `http://127.0.0.1:8000/briefs/`
- **Control Room:** `http://127.0.0.1:8000/control-room/`
- **API Swagger Docs:** `http://127.0.0.1:8000/api/docs/`
- **RSS Feed / Sitemap:** `http://127.0.0.1:8000/rss/` and `http://127.0.0.1:8000/sitemap.xml`

---

## Useful Management & Test Commands

```powershell
python manage.py fetch_news --provider all   # Sync RSS + configured News APIs
python manage.py cluster_articles            # Re-cluster & recompute Trust Scores
python manage.py test -v 2                   # Run full 28-test automated suite
```

---

## Enabling Optional External News APIs & Production DB

RSS feeds work immediately with zero API keys. To also enable **NewsData.io**, **GNews.io**, or **PostgreSQL**, update `.env`:

```env
NEWSDATA_API_KEY=your_key_here
GNEWS_API_KEY=your_key_here
DATABASE_URL=postgres://user:password@host:5432/bharat_news
DJANGO_DEBUG=False
```

---

## Legacy Reference
Migrated from the original PHP 8 / MySQL college mini-project v1.0 baseline (`htdocs/`) for clean ORM, security, mobile UX, and API extensibility.
