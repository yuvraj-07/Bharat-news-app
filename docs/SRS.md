# Software Requirements Specification (SRS)
## Bharat News — Digital News Platform & Multi-Source Verification System

**Document Version:** 2.2 (Near-Real-Time Sync + Bilingual EN/HI + Mobile/Perf Hardening)  
**Last Updated:** 2026-12-19  
**Project Type:** College Mini-Project (2-Developer Team)  
**Active Codebase:** Bharat News (`Bharat-news-app/`, Python 3.12 / Django 5.2)  
**Legacy Baseline (Reference):** Legacy Procedural PHP 8 / MySQL v1.0 mini-project  

---

## 1. Introduction

### 1.1 Purpose
This Software Requirements Specification (SRS) defines the complete, as-built technical architecture, database schema, functional requirements, API contracts, security controls, and evolution history of **Bharat News**. It reflects all changes implemented through **v2.2**, serving as an authoritative engineering reference for future updates, Phase 2 **AI Fake-News Verification**, and Phase 3 **Java Android mobile app** development.

### 1.2 Version Evolution Summary
| Version | Stack & Milestone | Key Changes |
| :--- | :--- | :--- |
| **v1.0** | Procedural PHP 8 + MySQL (`htdocs/`, default label *Desi News*) | Initial college mini-project: public Times-style homepage/article viewer, hidden `/control-room/`, JSON `/api/news.php`, manual uploads. |
| **v2.0** | Python 3.12 + Django 5.2 + DRF + HTMX | Clean framework migration fixing v1.0 debt (normalized FKs, immutable slugs, env secrets, login rate limiting, POST-only deletes, WebP image compression, Swagger docs), plus hybrid **RSS + NewsData/GNews** automated news ingestion. |
| **v2.1** | Editorial Redesign, Bug Hardening & Performance/UI Polish | 2-column Bento Top Stories + 4-col Spotlights; **StoryCluster** comparison; **Trust Runway**; **60s Briefs**; **Web Speech Audio Player**; SQLite WAL mode + session view-count dedupe; mobile slide-over drawer + non-overlapping search + Sun/Moon icon switch + 4-column accessible footer; GZip, `/favicon.ico`, LCP preload & `100` Accessibility/Best Practices/SEO. |
| **v2.2** | Near-Real-Time Sync, Bilingual EN ↔ HI & Perf Tuning | Concurrent conditional (`ETag`/`Last-Modified`/`304`) RSS fetching, 15-min GitHub Actions cron + cache-locked background refresh (`/freshness/` + toast banner), database-cached Hindi translation (`apps/core/i18n.py`, `translator.py` with keep-alive batching, non-blocking list views, sync/publish background warmup, and `translate_articles`), instant HTMX category/Briefs swaps + preloaded lead cards, `en-IN`/`hi-IN` audio switching, Control Room Hindi overrides, and `?lang=hi` API support. |

### 1.3 System Scope
Bharat News comprises four tightly integrated subsystems sharing one Django project and database:
1. **Public Editorial Web App (`apps.news`)** — Server-rendered HTML5 + HTMX reader portal with `Newsreader`/`Plus Jakarta Sans` typography, dark mode, animated breaking ticker, 60-Second Briefs deck, Audio News Player, and RSS/Sitemap feeds.
2. **Automated News Ingestion & Clustering Engine (`apps.ingestion`, `apps.news.services`)** — Scheduled and manual pipeline fetching Indian & World English stories via `feedparser` RSS feeds (active immediately) and pre-wired `NewsData.io` / `GNews.io` adapters, deduplicating, clustering overlapping outlets into `StoryCluster`, and computing initial trust scores.
3. **Unified Admin Control Room (`apps.dashboard`)** — Staff-authenticated editorial CMS (`/control-room/`) with unified sidebar navigation, rich HTML editor (`nh3`-sanitized), draft previews, protected categories, sync monitor, staff user management, and fact-check overrides.
4. **Public JSON REST API (`apps.api`)** — CORS-enabled Django REST Framework `/api/v1/` endpoints + OpenAPI/Swagger documentation (`/api/docs/`) engineered for a companion **Java Android (Retrofit + Gson)** client.

---

## 2. System Architecture & Technology Stack

### 2.1 Technology Stack
| Layer | Implementation Observed on Disk |
| :--- | :--- |
| **Language & Runtime** | Python 3.12 (`venv` in `.venv/`), Django `5.2.20` (`Django>=5.1,<6.0`) |
| **API & OpenAPI** | `djangorestframework`, `django-cors-headers`, `drf-spectacular` (Swagger UI) |
| **News Ingestion** | `feedparser`, `requests` |
| **Security & Media** | `nh3` (Rust HTML sanitizer), `Pillow` (image validation + EXIF normalize + WebP compression), `python-dotenv` |
| **Database** | SQLite (`db.sqlite3`) for local development; PostgreSQL via `dj-database-url` + `psycopg[binary]` for production |
| **Static & Serving** | Custom CSS (`static/css/bharat.css`), bilingual audio JS (`static/js/bharat-audio.js`), HTMX `2.0.4`, `GZipMiddleware`, `whitenoise`, `gunicorn` |
| **Automation** | Django `fetch_news` & `cluster_articles`, stale-while-revalidate background sync (`AUTO_SYNC_INTERVAL_SECONDS=900`), `.github/workflows/sync_news.yml` (15-min cron) |
| **Timezone** | `Asia/Kolkata` (`USE_TZ = True`) |

### 2.2 Repository Structure (`bharat-news/`)
```text
bharat-news/
├── manage.py
├── requirements.txt
├── README.md
├── .env / .env.example
├── .gitignore
├── .github/workflows/sync_news.yml      # 15-minute scheduled POST /internal/sync-news/
├── config/
│   ├── settings.py                      # Env config, SQLite WAL / Postgres, GZip, DRF, CORS, auto-sync/translate flags
│   ├── urls.py                          # Root routes: /, /favicon.ico, /control-room/, /api/, /internal/, /sitemap.xml
│   ├── wsgi.py / asgi.py
├── apps/
│   ├── core/
│   │   ├── models.py                    # SiteSettings singleton (pk=1)
│   │   ├── signals.py                   # SQLite WAL PRAGMA hook & SiteSettings post_delete logo cleanup
│   │   ├── i18n.py                      # EN / HI UI dictionaries, cookie/query resolver, category translations
│   │   ├── translator.py                # Pooled/batched HTML+text Hindi translator & non-blocking background warmup
│   │   ├── context_processors.py        # Injects site_settings, nav_categories, asset_version, lang, t
│   │   ├── utils.py                     # validate_hex_color, extract_youtube_embed, sanitize_rich_html, optimize_uploaded_image
│   │   └── admin.py
│   ├── news/
│   │   ├── models.py                    # Category, StoryCluster, Article (+ brief_summary & verification fields)
│   │   ├── services.py                  # Headline tokenizer, StoryCluster matching, tone/credibility scorer
│   │   ├── views.py                     # home, category_feed, briefs_view, article_detail (+ HTMX partials)
│   │   ├── feeds.py / sitemaps.py / urls.py / admin.py / tests.py
│   │   └── management/commands/{cluster_articles.py, translate_articles.py}
│   ├── ingestion/
│   │   ├── models.py                    # RSSFeedSource, SyncLog
│   │   ├── providers.py                 # RSSProvider, NewsDataProvider, GNewsProvider, outlet & entity cleanup
│   │   ├── services.py                  # sync_news() deduplication + auto-clustering hook
│   │   ├── views.py / urls.py / admin.py / tests.py
│   │   ├── management/commands/fetch_news.py
│   │   └── migrations/0002_seed_defaults.py  # One-time seed (SiteSettings, 10 Categories, 9 RSS feeds)
│   ├── dashboard/
│   │   ├── forms.py / views.py / urls.py / tests.py
│   └── api/
│       ├── pagination.py / serializers.py / views.py / urls.py / tests.py
├── static/
│   ├── css/bharat.css                   # Responsive newspaper/bento UI, dark mode, Briefs & Audio dock styles
│   └── js/bharat-audio.js               # Persistent Web Speech API player & queue manager
└── templates/
    ├── base.html
    ├── news/{home.html, briefs.html, article_detail.html, partials/feed_section.html}
    └── dashboard/{base_admin.html, login.html, index.html, news_list.html, news_edit.html, categories.html, sync_center.html, settings.html, change_password.html, users.html}
```

### 2.3 High-Level Architecture
```mermaid
flowchart LR
    RSS["9 RSS Feeds (The Hindu, NDTV, TOI, BBC)"] --> Sync["ingestion.services.sync_news()"]
    APIExt["NewsData.io / GNews (optional via .env)"] --> Sync
    Sync --> Cluster["news.services.cluster_and_score_article()"]
    Cluster --> DB[("SQLite / PostgreSQL")]

    Admin["Staff / Editors (/control-room/)"] --> DB
    Admin -->|Upload Image| Media["WebP Media Storage (media/)"]

    DB --> WebUI["Public Web Portal + /briefs/ (HTMX + Audio JS)"]
    DB --> RestAPI["DRF JSON API (/api/v1/* + /api/docs/)"]
    RestAPI -->|Future Retrofit + Gson| Android["Java Android App"]
```

---

## 3. Database Schema (Normalized Django ORM)

### 3.1 `core_sitesettings` (`SiteSettings`, Singleton `pk=1`)
| Field | Type / Constraint | Default / Purpose |
| :--- | :--- | :--- |
| `site_name` | `CharField(120)` | `'Bharat News'` |
| `tagline` | `CharField(255)` | `'India • World • Business • Technology • Sports'` |
| `logo` / `logo_url` | `ImageField` / `URLField(500)` | Uploaded logo (WebP) or external URL (`resolved_logo_url`) |
| `primary_color` | `CharField(7)` | `'#e31e24'` (validated `#RRGGBB`) |
| `secondary_color` | `CharField(7)` | `'#111827'` (validated `#RRGGBB`) |
| `meta_description` | `TextField` | SEO description |
| `footer_text` | `TextField` | Brand footer copy |
| `contact_email` | `EmailField` | Editorial mailto address (rendered only when non-empty) |

### 3.2 `news_category` (`Category`)
| Field | Type / Constraint | Purpose |
| :--- | :--- | :--- |
| `name` | `CharField(100, unique=True)` | Editorial category name |
| `slug` | `SlugField(120, unique=True)` | Clean URL identifier (`/category/<slug>/`) |
| `is_protected` | `BooleanField(default=False)` | `True` for `'General'`; blocks deletion |
| `created_at` | `DateTimeField(auto_now_add=True)` | Creation timestamp |

Seeded once via `0002_seed_defaults`: `General` (protected), `National`, `World`, `Business`, `Technology`, `Sports`, `Entertainment`, `Politics`, `Health`, `Education`.

### 3.3 `news_storycluster` (`StoryCluster`)
Groups multiple outlets covering the same real-world news event:
- `title` (`CharField(255)`), `slug` (`SlugField(280, unique=True)`), `category` (`FK -> Category, SET_NULL`), `created_at`, `updated_at`.

### 3.4 `news_article` (`Article`)
| Field | Type / Constraint | Purpose |
| :--- | :--- | :--- |
| `title` / `slug` | `CharField(255)` / `SlugField(280, unique=True)` | **Slug is immutable on edit** unless `regenerate_slug` is checked |
| `category` | `FK -> Category, PROTECT` | Indexed category relation |
| `cluster` | `FK -> StoryCluster, SET_NULL, null=True` | Shared event cluster for coverage comparison |
| `author` | `FK -> User, SET_NULL, null=True` | Staff author attribution for manual articles |
| `excerpt` / `brief_summary` | `TextField` / `CharField(420)` | Card summary (`220` chars) & 60-Second Briefs digest (`360` chars) auto-filled if empty |
| `content` | `TextField` | Rich HTML sanitized on `save()` via `nh3.clean()` |
| `title_hi` / `excerpt_hi` / `brief_summary_hi` / `content_hi` | `CharField` / `TextField` | Cached Hindi translations (auto-populated when `lang='hi'` or editable in Control Room) |
| `hindi_translated_at` | `DateTimeField(null=True)` | Timestamp of last cached Hindi translation |
| `image` / `external_image_url` | `ImageField` / `URLField(1000)` | WebP-compressed uploads or external feed thumbnail URL |
| `youtube_url` | `URLField(500)` | Parsed by `extract_youtube_embed()` |
| `source_type` | `CharField(20)` (`manual`, `api`, `rss`) | Origin classification |
| `source_name` / `source_url` | `CharField(120)` / `URLField(1000, unique=True, null=True)` | Clean publisher name & deduplication key |
| `status` | `CharField(20)` (`draft`, `published`, `hidden`) | Indexed visibility status |
| `is_featured` / `is_breaking` | `BooleanField` | Explicit editorial hero/ticker prioritization flags |
| `views_count` | `PositiveIntegerField(default=0)` | Incremented atomically via `F('views_count') + 1` |
| `verification_status` | `CharField(25)` (`unverified`, `multi_source`, `verified_true`, `disputed`, `misleading`) | Phase 1 corroboration / Phase 2 AI verdict |
| `credibility_score` | `PositiveSmallIntegerField(default=62)` | Clamped `0–100` trust score |
| `fact_check_notes` | `TextField` | Newline-separated transparency & AI check explanations |
| `checked_at` | `DateTimeField(null=True)` | Timestamp of last automated/manual/AI verification |
| `published_at` / `created_at` / `updated_at` | `DateTimeField` | Auto-set `published_at` on publish; preserved if moved back to draft |

### 3.5 `ingestion_rssfeedsource` & `ingestion_synclog`
- `RSSFeedSource`: `name`, `feed_url` (unique), `default_category` (`FK -> Category`), `is_active`, `etag`, `last_modified_header`, `last_fetched_at`, `created_at`.
- `SyncLog`: `provider`, `status` (`success`, `partial`, `failed`), `fetched_count`, `inserted_count`, `skipped_duplicates`, `error_message`, `ran_at`.

---

## 4. Functional Requirements

### 4.1 Core Utilities (`apps/core/`)
- **FR-CORE-01 (CSS/JS Cache-Busting):** `site_context()` exposes `asset_version` from `static/css/bharat.css` mtime so browsers immediately load updated assets via `?v={{ asset_version }}`.
- **FR-CORE-02 (Sanitization & Validation):** `sanitize_rich_html()` cleans HTML via `nh3` (`ALLOWED_HTML_TAGS`, `noopener noreferrer nofollow` on links). `validate_hex_color()` enforces `#RRGGBB`.
- **FR-CORE-03 (Image Pipeline):** `optimize_uploaded_image()` rejects files `> 5 MB`, verifies image binary headers via Pillow, normalizes EXIF orientation, downscales to max `1400×1400`, and converts to `.webp` (`quality=84`) with random 24-hex filenames.
- **FR-CORE-04 (YouTube Parser):** `extract_youtube_embed()` parses `youtu.be/<id>`, `youtube.com/watch` (any query parameter order), `/embed/`, `/shorts/`, and `/live/` using `urllib.parse`.

### 4.2 Public Web App (`apps/news/`)
- **FR-PUB-01 (Top Stories & Trending):** On unfiltered Page 1, renders **Top Stories** (Lead Hero excluding only lead ID from Latest News + **Trending & Top Picks** top 4 stories by `views_count`) and **Category Spotlights** (up to 4 active categories below Latest News).
- **FR-PUB-02 (Latest News Grid & Filtering):** Displays 12 stories/page with uniform 16:9 images (`referrerpolicy="no-referrer"`, gradient fallback on error), category lead preloading (`fetchpriority="high"` on first card), clamped titles/excerpts, clean `source_name`, trust pills, keyword search (`?q=`), category routes (`/category/<slug>/`), and `?verified=1`, updated smoothly via HTMX swaps across top-nav, drawer, Spotlights, and filters (non-blocking Hindi rendering reads DB cache directly and queues background warmup only for uncached items).
- **FR-PUB-03 (Breaking News Ticker):** Continuous marquee excluding `DISPUTED`, `MISLEADING`, or `< 50` score items; respects `?verified=1`.
- **FR-PUB-04 (60-Second Briefs Mode `/briefs/`):** Displays up to 24 brief cards with preloaded hero card, instant HTMX category/filter swaps, `↑`/`↓` keyboard & mobile touch-swipe navigation, expandable **Compare Coverage** outlet lists, and **Play Briefing Queue** audio integration.
- **FR-PUB-05 (Bilingual Audio Briefing Player):** `bharat-audio.js` provides a floating persistent dock using Web Speech API (`en-IN` and `hi-IN` voice auto-matching) with Play/Pause, Next/Prev Story, and `1.0x`/`1.25x`/`1.5x` playback speed for single articles and multi-story queues.
- **FR-PUB-06 (Article Reader & Transparency):** `/news/<slug>/` renders reading progress bar, `A-`/`A+` font controls (`localStorage`), Deep Read Mode, **Credibility & Corroboration Check** panel (`0–100` meter + `fact_check_notes`), **How Other Outlets Are Covering This** comparison list, external source attribution CTA, lazy YouTube embed, WhatsApp/X/Copy share bar, Open Graph tags, and 3 balanced related articles. Drafts return `404` publicly unless staff passes `?preview=1`.
- **FR-PUB-07 (Discovery, Language & Freshness Endpoints):** Provides `/rss/`, `/sitemap.xml`, `/robots.txt`, `/favicon.ico`, `/lang/<en|hi>/` (cookie-persisted with open-redirect protection), and `/freshness/` JSON wire freshness checks.

### 4.3 News Ingestion & Multi-Source Clustering (`apps/ingestion/`, `apps/news/services.py`)
- **FR-ING-01 (Concurrent Conditional Providers):** `RSSProvider` fetches active `RSSFeedSource` feeds concurrently via `ThreadPoolExecutor` with **`If-None-Match` (`ETag`) / `If-Modified-Since` (`304 Not Modified`)** support, decodes HTML entities (`html.unescape`), extracts clean outlet names (`_clean_rss_outlet()`), and extracts thumbnails. `NewsDataProvider` and `GNewsProvider` activate automatically when `NEWSDATA_API_KEY` / `GNEWS_API_KEY` are set in `.env`.
- **FR-ING-02 (Deduplication, Stale-While-Revalidate & Hindi Warmup):** `sync_news()` skips existing `source_url` or normalized duplicate titles, auto-publishes valid entries, updates `RSSFeedSource` conditional headers + `last_fetched_at`, records a `SyncLog`, and queues `trigger_background_hindi_warmup()` for newly inserted articles. `maybe_trigger_background_sync()` launches one cache-locked daemon refresh (`SYNC_LOCK_KEY`) on stale visitor requests (`>= AUTO_SYNC_INTERVAL_SECONDS`) without blocking page rendering.
- **FR-ING-03 (Clustering & Phase 1 Trust Scoring):** `cluster_and_score_article()` compares headline keyword tokens within a `±72h` window (`headlines_match`), assigns a shared `StoryCluster`, evaluates headline sensationalism (excessive ALL-CAPS, `!!`, clickbait terms), upgrades multi-source clusters (`>= 2` outlets) to `multi_source` with boosted `credibility_score`, and preserves manual/AI overrides (`VERIFIED_TRUE`, `DISPUTED`, `MISLEADING`).
- **FR-ING-04 (Scheduling & Commands):** CLI commands `python manage.py fetch_news`, `python manage.py cluster_articles`, and `python manage.py translate_articles`, plus `POST /internal/sync-news/` verified via `hmac.compare_digest` against `X-Sync-Secret` (triggered every 15 minutes by `.github/workflows/sync_news.yml`).

### 4.4 Admin Control Room (`apps/dashboard/`)
- **FR-ADM-01 (Hardened Auth & Rate Limiting):** `login_view` checks `user.is_staff`, throttles after 5 failed attempts per `(ip, username)` for 600s via Django cache, and enforces `POST` logout.
- **FR-ADM-02 (Unified Editorial CMS):** Shared sidebar across Dashboard (`/control-room/`), Manage News (`/control-room/news/`), Rich Article Editor (`/control-room/news/new/`, `/control-room/news/<id>/edit/` with image removal, opt-in slug regeneration, Draft Preview, Fact-Check overrides, and optional Hindi translation overrides with automatic stale-Hindi cache invalidation on English edits), POST-only deletes & quick status flips, Categories (`/control-room/categories/`), Daily Sync Monitor (`/control-room/sync/`), Settings, Staff Accounts, and Password Change.

### 4.5 Public Bilingual JSON REST API (`apps/api/`)
- **FR-API-01 (Endpoints):**
  - `GET /api/` — Discovery metadata (`version: 2.1`)
  - `GET /api/v1/news/` — Paginated (`page`, `limit` 1–50), filters: `lang` (`en`/`hi`), `category`, `q`, `source_type`, `featured`, `breaking`, `verified`
  - `GET /api/v1/news/<slug_or_id>/` — Single published article (`404` if missing/draft, supports `?lang=hi`) including `related_coverage[]`
  - `GET /api/v1/categories/` — Categories with `articles_count > 0` (supports `?lang=hi`)
  - `GET /api/v1/settings/` — Public branding config
  - `GET /api/schema/` & `GET /api/docs/` — Staff-only (`IsAdminUser` + `SessionAuthentication`) OpenAPI 3 schema & Swagger UI (disabled anonymously and disallowed in `robots.txt`)
- **FR-API-02 (Verification, Brief & Bilingual Fields):** Article payloads include `lang`, `title_hi`, `brief_summary`, `brief_summary_hi`, `sources_count`, `verification_status`, `credibility_score`, `fact_check_notes`, `checked_at`, and `related_coverage` (on detail).

---

## 5. Security, Testing & Verification Baseline
- **Security Controls:** Env-isolated secrets (`.env`), CSRF tokens + dynamic `CSRF_TRUSTED_ORIGINS` & `SECURE_PROXY_SSL_HEADER` behind trusted proxies, `nh3` XSS sanitization on English & Hindi article HTML, Pillow binary verification on uploads, `HttpOnly`/`SameSite=Lax` session cookies (`Secure` when `DEBUG=False`), brute-force login throttle, open-redirect validation (`url_has_allowed_host_and_scheme`) on `/lang/<lang_code>/`, constant-time `X-Sync-Secret` / `Bearer CRON_SECRET` verification on `/internal/sync-news/`, staff-only Swagger/OpenAPI endpoints (`/api/docs/`, `/api/schema/`), `AnonRateThrottle` (`60/minute`) on API endpoints, and no public tech-stack/API disclosure in reader footer/drawer UI.
- **Automated Test Coverage:** 38 automated Django tests across `apps/news/tests.py`, `apps/ingestion/tests.py`, `apps/dashboard/tests.py`, and `apps/api/tests.py` covering model rules, sanitization, image optimization, conditional `ETag`/`304` RSS ingestion, background sync locking, `Bearer CRON_SECRET` inline pre-translation sync, non-blocking Hindi views/briefs + `translate_articles` backfill + batched keep-alive translation + stale-Hindi invalidation, secret webhook auth, login lockout, protected category deletion, clustering/scoring, Briefs mode, draft preview, compression/favicon, staff-only Swagger & `429` API throttling, clean public footer assertions, and accessibility contracts.
- **Known Operational Notes for Vercel / Cloud Deployment:**
  - Configured with `pyproject.toml` (`config.wsgi:application`), `vercel.json` (`collectstatic` build + 60s WSGI limit), and `.vercelignore`. Switch `DATABASE_URL` to managed PostgreSQL (**Neon Postgres** via Vercel Marketplace), set `DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and `SYNC_SECRET`, and configure cloud media storage (Vercel Blob / Cloudinary / S3) if manual Control Room uploads must persist across serverless instances.
