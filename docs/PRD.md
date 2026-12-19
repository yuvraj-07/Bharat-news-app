# Product Requirements Document (PRD)
## Bharat News — Smart Digital News Portal & Verification Platform

**Document Version:** 2.1 (Python/Django Release + Editorial & Trust Features)  
**Last Updated:** 2026-12-18  
**Origin:** College Mini-Project (2-Developer Team, Migrated from PHP v1.0 to Python/Django 5)  

---

## 1. Product Vision & Evolution

### 1.1 Problem Statement
Traditional student news portals are static CRUD blogs where every story must be added manually, articles look flat, readers cannot verify whether a headline is backed by multiple outlets or sensational clickbait, and there is no companion digest or audio mode for busy mobile users.

### 1.2 Product Goal
**Bharat News** solves this by uniting four pillars in one self-hosted Python/Django platform:
1. **Always-Fresh Hybrid Newsroom:** Automatically fetches Indian & global English news every 6 hours via RSS feeds (and optional NewsData/GNews APIs) alongside original editorial reporting from the team.
2. **Magazine-Grade Editorial UX:** Newspaper serif typography, clear Top Stories / Trending / Latest News / Category Spotlights hierarchy, Light/Dark modes, and distraction-free Deep Read controls.
3. **Reader-First Differentiators:** **60-Second Briefs Mode**, **Audio News Briefing Player**, and **Multi-Source Coverage Comparison**—features rarely found outside flagship apps like *Inshorts* and *Ground News*.
4. **Built-In Trust & Future AI Runway:** Automatic multi-source corroboration + headline tone checking today (`0–100` Trust Score), wired straight into structured verification fields ready for a **Phase 2 AI Fake-News Verification Engine** and **Phase 3 Java Android App**.

---

## 2. Target Users & Personas

| Persona | Needs & Goals | Primary Surface |
| :--- | :--- | :--- |
| **Daily News Reader** | Fast overview of Top Stories, 60-second quick summaries during commutes, audio listening, dark/deep-read comfort, and confidence that headlines aren't clickbait/rumors. | `/`, `/briefs/`, `/news/<slug>/` |
| **Editorial Staff / Admin (2-Person Team)** | Unified Control Room to publish rich articles, preview drafts, manage categories, customize brand theme, monitor 6-hour RSS/API syncs, and manually verify or flag misleading claims. | `/control-room/` |
| **Future Java Android App** | Reliable, documented JSON REST endpoints exposing headlines, 60s briefs, multi-source comparisons, and AI/trust badges via Retrofit + Gson. | `/api/v1/`, `/api/docs/` |

---

## 3. Shipped Feature Inventory (Current v2.1 Baseline)

### 3.1 Modern Editorial Frontend (`/` & `/category/<slug>/`)
- **Clean Masthead & Mode Switcher:** Edition badge, IST date, RSS link, Dark/Light mode toggle, live search bar, `⚡ 60s Briefs` quick toggle, and single-row category navigation.
- **Animated Breaking Ticker:** Continuous marquee ticker automatically suppressing disputed/misleading or low-trust (`< 50`) stories.
- **Top Stories + Trending & Top Picks Hero:** 2-column Bento layout featuring the #1 lead story alongside a matching-height **Trending & Top Picks** 4-story panel (`views_count` ranked) and a one-click **▶ Play Daily Audio Briefing** button.
- **Latest News Uniform Grid:** 3-column desktop / 2-column tablet / 1-column mobile layout with **All Stories** vs **✓ Multi-Source Verified** HTMX filter chips, clamped 3-line titles, 2-line excerpts, clean outlet badges (*The Hindu*, *NDTV*, *Times of India*, *BBC News*), and trust pills.
- **Explore by Category Spotlights:** 4-column category showcase cards (*National*, *World*, *Technology*, *Business*) below Latest News.

### 3.2 Unique Reader Features (Beyond Basic News Apps)
- **60-Second Briefs Mode (`/briefs/`):** Inshorts-inspired card deck with concise summaries (`brief_summary`), `↑`/`↓` keyboard & mobile touch-swipe controls, `✓ Multi-Source Only` filter, expandable **⚖ Compare Coverage across X Outlets** drawer, and continuous **▶ Play Briefing Queue** playback.
- **Persistent Audio News Briefing Player:** Floating player dock powered by Web Speech API (`en-IN`) supporting Play/Pause, Next Story, and `1.0x` / `1.25x` / `1.5x` speed for both single articles and multi-story playlists.
- **Multi-Source Story Clustering & Comparison:** Python headline-similarity clustering (`StoryCluster`) links stories from independent outlets covering the same event and displays a **⚖ How Other Outlets Are Covering This** panel on article pages.
- **Credibility & Verification Context Card (AI Runway):** Displays `verification_status`, a `0–100` Trust Meter, corroboration count, and transparent bulleted checks (`fact_check_notes`), combining outlet corroboration with sensationalism/clickbait detection.
- **Reader Comfort Toolbar (`/news/<slug>/`):** Scroll progress bar, persistent `A-` / `A+` text sizing, distraction-free **Deep Read Mode**, WhatsApp/X/Copy Share bar, lazy YouTube embeds, Open Graph tags, and 3 balanced related articles.

### 3.3 Automated Hybrid News Sync (`apps.ingestion`)
- **Zero-Key RSS Ingestion:** Pre-configured with 9 curated Indian & World English feeds (`feedparser`), HTML entity decoding, clean outlet naming, and duplicate prevention by `source_url` & title.
- **Pre-Wired External APIs:** `NewsData.io` and `GNews.io` adapters ready via `.env` (`NEWSDATA_API_KEY`, `GNEWS_API_KEY`).
- **6-Hour Automation + Manual Controls:** GitHub Actions cron workflow (`.github/workflows/sync_news.yml`) calling `POST /internal/sync-news/` (`X-Sync-Secret`), CLI `fetch_news` & `cluster_articles`, plus a Control Room Sync Monitor with **Sync Now** and **Re-Cluster & Score** triggers.

### 3.4 Unified Control Room (`/control-room/`)
- Rate-limited staff login, shared dark sidebar across all pages, searchable/filterable article manager (`status`, `category`, `origin`), rich-text editor (`nh3` sanitized) with Pillow WebP compression, Draft Preview (`?preview=1`), immutable slugs (opt-in regeneration), protected `General` category, Staff User management for multi-author teams, live Theme/Branding Settings, and Fact-Check overrides.

### 3.5 Java-Ready JSON REST API (`/api/v1/` & `/api/docs/`)
- Open-CORS endpoints for news list (`?page=`, `?limit=`, `?category=`, `?q=`, `?verified=1`, `?featured=1`, `?breaking=1`), single article detail (including `related_coverage[]`), active categories, site settings, and interactive Swagger docs (`/api/docs/`).

---

## 4. Core User Journeys (Current)

1. **Quick Morning Catch-Up (Briefs + Audio):** Open `/` → click **⚡ 60s Briefs** (or **▶ Play Daily Audio Briefing**) → swipe or press `↓` through 60-word summaries while listening hands-free at `1.25x`.
2. **Verify & Compare Breaking News:** Spot `2 Outlets` badge on a headline → open `/news/<slug>/` → inspect **Credibility & Corroboration Check** (`76/100`) and expand **How Other Outlets Are Covering This** to compare *The Hindu* vs *NDTV* / *Times of India* framing.
3. **Publish Original Story & Flag Claims (Admin):** Sign in at `/control-room/login/` → **+ Add News** → write rich content, upload cover photo (auto-converted to `.webp`), preview draft (`Save & Preview Draft ↗`), optionally set verification verdict (`Verified True` / `Disputed` / `Misleading`), and publish.
4. **Refresh Daily Wire:** Automated cron runs every 6 hours (or admin clicks **Sync All Sources Now** in `/control-room/sync/`) → fetches new stories, removes duplicates, clusters matching events, scores credibility, and publishes immediately.

---

## 5. Future Roadmap (Phase 2 & Phase 3)

| Phase | Initiative | How Current v2.1 Prepares For It |
| :--- | :--- | :--- |
| **Phase 2 (Next)** | **AI Fake-News & Claim Verification Engine** | Plug an LLM/NLI service (e.g., Gemini API + web grounding) into `apps/news/services.py` to analyze full `Article.content` + `StoryCluster` siblings and write verdicts directly into existing `verification_status`, `credibility_score`, `fact_check_notes`, and `checked_at` fields—immediately updating web badges, `?verified=1` filters, and API payloads. |
| **Phase 3** | **Native Java Android App** | Consume `/api/v1/news/`, `/api/v1/categories/`, `/api/v1/settings/`, and `/api/schema/` using **Retrofit 2 + Gson + Glide**; all Briefs, Multi-Source Coverage, and Verification fields are already in the API contract. |
| **Phase 4** | **Production Cloud Scaling & Personalization** | Switch `.env` `DATABASE_URL` to managed PostgreSQL (`Neon`/`Supabase`), add Cloudinary/S3 media storage, Developing Story Timelines, and `localStorage` saved bookmarks / "For You" topic mixes. |
