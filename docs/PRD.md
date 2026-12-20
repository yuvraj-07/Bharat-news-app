# Product Requirements Document (PRD)
## Bharat News — Smart Digital News Portal & Verification Platform

**Document Version:** 2.2 (Near-Real-Time Sync + English/Hindi Bilingual Experience + Responsive/Perf Hardening)  
**Last Updated:** 2026-12-19  
**Origin:** College Mini-Project (2-Developer Team, Migrated from PHP v1.0 to Python/Django 5)  

---

## 1. Product Vision & Evolution

### 1.1 Problem Statement
Traditional student news portals are static CRUD blogs where every story must be added manually, articles look flat, readers cannot verify whether a headline is backed by multiple outlets or sensational clickbait, and there is no companion digest or audio mode for busy mobile users.

### 1.2 Product Goal
**Bharat News** solves this by uniting five pillars in one self-hosted Python/Django platform:
1. **Near-Real-Time Hybrid Newsroom:** Concurrent `ETag`/`Last-Modified` RSS polling every 15 minutes plus stale-while-revalidate background refreshing on visit alongside original editorial reporting.
2. **Bilingual Indian Experience (`EN` ↔ `हिंदी`):** Instant language switching across navigation, section headings, database-cached Hindi news headlines/summaries/articles, and Web Speech `en-IN` / `hi-IN` audio briefings.
3. **Magazine-Grade Mobile-First UX:** Newspaper serif typography, slide-over mobile drawer, non-overlapping search tray, Sun/Moon icon theme switcher, multi-column accessible footer, and distraction-free Deep Read controls.
4. **Reader-First Differentiators:** **60-Second Briefs Mode**, **Audio News Briefing Player**, and **Multi-Source Coverage Comparison**.
5. **Built-In Trust & Future AI Runway:** Automatic multi-source corroboration + headline tone checking today (`0–100` Trust Score), wired straight into structured verification fields ready for a **Phase 2 AI Fake-News Verification Engine** and **Phase 3 Java Android App**.

---

## 2. Target Users & Personas

| Persona | Needs & Goals | Primary Surface |
| :--- | :--- | :--- |
| **Daily News Reader** | Fast overview of Top Stories, 60-second quick summaries during commutes, audio listening, dark/deep-read comfort, and confidence that headlines aren't clickbait/rumors. | `/`, `/briefs/`, `/news/<slug>/` |
| **Editorial Staff / Admin (2-Person Team)** | Unified Control Room to publish rich articles, preview drafts, manage categories, customize brand theme, monitor 15-minute RSS/API syncs, and manually verify or flag misleading claims. | `/control-room/` |
| **Future Java Android App** | Reliable, documented JSON REST endpoints exposing headlines, 60s briefs, multi-source comparisons, and AI/trust badges via Retrofit + Gson. | `/api/v1/`, `/api/docs/` |

---

## 3. Shipped Feature Inventory (Current v2.2 Baseline)

### 3.1 Modern Bilingual Editorial Frontend (`/`, `/category/<slug>/`, `/lang/<en|hi>/`)
- **Responsive Masthead & Mobile Drawer:** `[EN | हिं]` language toggle, Sun/Moon SVG theme switch, collapsible full-width mobile search bar, `⚡ 60s Briefs` quick toggle, scrollable category strip, and slide-over mobile drawer (`#mobileDrawer`).
- **Animated Breaking Ticker:** High-contrast crimson marquee synced dynamically with HTMX filters and suppressing disputed/misleading or low-trust (`< 50`) stories.
- **Top Stories + Trending & Top Picks Hero:** 2-column Bento layout featuring the `#1` preloaded lead story (`fetchpriority="high"`) alongside a **Trending & Top Picks** 4-story panel and one-click bilingual **Play Daily Audio Briefing**.
- **Latest News Uniform Grid, Instant Category Swaps & Live Freshness Banner:** 3-column desktop / 2-column tablet / 1-column mobile layout with instant HTMX category navigation, hero image preloading across Home and category feeds, **All Stories** vs **✓ Multi-Source Verified** filters, lazy offscreen Spotlights, and `/freshness/` polling.
- **Modern Accessible 4-Column Footer:** Brand highlights, 2-column section links, formats, newsroom links, and `Back to top` navigation (`100` Lighthouse Accessibility / Best Practices / SEO).

### 3.2 Unique Reader & Bilingual Features
- **English ↔ Hindi Bilingual Translation (`apps/core/i18n.py`, `apps/core/translator.py`):** Translates static UI chrome, category labels, and pre-caches article headlines, excerpts, 60s briefs, and sanitized HTML bodies in the database via non-blocking background warmup (on sync, editorial publish, and `manage.py translate_articles`) with keep-alive `Session` batching so page loads and category switches stay near-instant (`LCP <= 1.85 s` on throttled Slow 4G).
- **60-Second Briefs Mode (`/briefs/`):** Inshorts-inspired card deck with preloaded lead imagery, instant HTMX category/filter swaps, bilingual `brief_summary`, `↑`/`↓` keyboard & mobile touch-swipe controls, `✓ Multi-Source Only` filter, expandable coverage comparison drawers, and continuous **Play Briefing Queue**.
- **Persistent Bilingual Audio Briefing Player:** Floating player dock powered by Web Speech API automatically selecting **`en-IN`** or **`hi-IN`** voices based on story language, with Play/Pause, Next/Prev, and `1.0x` / `1.25x` / `1.5x` playback speed.
- **Multi-Source Story Clustering & Comparison:** Python headline-similarity clustering (`StoryCluster`) links stories from independent outlets and displays **How Other Outlets Are Covering This** on article pages.
- **Credibility & Verification Context Card (AI Runway):** Displays `verification_status`, `0–100` Trust Meter, corroboration count, and `fact_check_notes`.
- **Reader Comfort Toolbar (`/news/<slug>/`):** Scroll progress bar, persistent `A-` / `A+` text sizing, distraction-free **Deep Read Mode**, WhatsApp/X/Copy Share bar, lazy YouTube embeds, Open Graph tags, and 3 balanced related articles.

### 3.3 Near-Real-Time Hybrid News Sync (`apps.ingestion`)
- **Concurrent Conditional RSS Ingestion:** Pre-configured 9 Indian & World English feeds (`feedparser`) fetched concurrently via thread pool with **`ETag` / `Last-Modified` (`304 Not Modified`)** headers, HTML entity decoding, and clean deduplication.
- **Stale-While-Revalidate + 15-Minute Cron:** Automatic cache-locked background refresh triggers on stale page loads (`AUTO_SYNC_INTERVAL_SECONDS=900`) without slowing page render, plus a 15-minute GitHub Actions workflow (`.github/workflows/sync_news.yml` → `POST /internal/sync-news/`).
- **Pre-Wired External APIs:** `NewsData.io` and `GNews.io` adapters ready via `.env` (`NEWSDATA_API_KEY`, `GNEWS_API_KEY`).

### 3.4 Unified Control Room (`/control-room/`)
- Rate-limited staff login, shared dark sidebar across all pages, searchable/filterable article manager, rich-text editor (`nh3` sanitized) with Pillow WebP compression, optional Hindi translation override panel + auto-invalidation when English headlines/content are rewritten, Draft Preview (`?preview=1`), immutable slugs, protected `General` category, Staff User management, live Theme/Branding Settings, and Fact-Check overrides.

### 3.5 Bilingual Java-Ready JSON REST API (`/api/v1/` & Staff-Only `/api/docs/`)
- Rate-limited, open-CORS endpoints supporting `?lang=hi` alongside `?page=`, `?limit=`, `?category=`, `?q=`, `?verified=1`, `?featured=1`, `?breaking=1`, single article detail (`related_coverage[]`), active categories, site settings, and staff-only Swagger UI (`/api/docs/`, hidden from public reader footer/drawer).

---

## 4. Core User Journeys (Current)

1. **Quick Morning Catch-Up (Briefs + Audio):** Open `/` → click **⚡ 60s Briefs** (or **▶ Play Daily Audio Briefing**) → swipe or press `↓` through 60-word summaries while listening hands-free at `1.25x`.
2. **Verify & Compare Breaking News:** Spot `2 Outlets` badge on a headline → open `/news/<slug>/` → inspect **Credibility & Corroboration Check** (`76/100`) and expand **How Other Outlets Are Covering This** to compare *The Hindu* vs *NDTV* / *Times of India* framing.
3. **Publish Original Story & Flag Claims (Admin):** Sign in at `/control-room/login/` → **+ Add News** → write rich content, upload cover photo (auto-converted to `.webp`), preview draft (`Save & Preview Draft ↗`), optionally set verification verdict (`Verified True` / `Disputed` / `Misleading`), and publish.
4. **Refresh Daily Wire:** Automated cron runs every 15 minutes and stale visitor loads trigger background refreshes (or admin clicks **Sync All Sources Now** in `/control-room/sync/`) → fetches new stories, removes duplicates, clusters matching events, scores credibility, and publishes immediately.

---

## 5. Future Roadmap (Phase 2 & Phase 3)

| Phase | Initiative | How Current v2.2 Prepares For It |
| :--- | :--- | :--- |
| **Phase 2 (Next)** | **AI Fake-News & Claim Verification Engine** | Plug an LLM/NLI service (e.g., Gemini API + web grounding) into `apps/news/services.py` to analyze full `Article.content` + `StoryCluster` siblings and write verdicts directly into existing `verification_status`, `credibility_score`, `fact_check_notes`, and `checked_at` fields—immediately updating web badges, `?verified=1` filters, and API payloads. |
| **Phase 3** | **Native Java Android App** | Consume `/api/v1/news/`, `/api/v1/categories/`, `/api/v1/settings/`, and `/api/schema/` using **Retrofit 2 + Gson + Glide**; all Briefs, Multi-Source Coverage, and Verification fields are already in the API contract. |
| **Phase 4** | **Production Cloud Scaling & Personalization** | Switch `.env` `DATABASE_URL` to managed PostgreSQL (`Neon`/`Supabase`), add Cloudinary/S3 media storage, Developing Story Timelines, and `localStorage` saved bookmarks / "For You" topic mixes. |
