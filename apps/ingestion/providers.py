import calendar
import html
import re
from dataclasses import dataclass
from datetime import datetime, timezone as dt_timezone
from typing import Protocol

import feedparser
import requests
from django.conf import settings
from django.utils import timezone

from apps.core.utils import html_to_plain_excerpt, sanitize_rich_html
from apps.ingestion.models import RSSFeedSource
from apps.news.models import Article

IMG_SRC_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.IGNORECASE)
REQUEST_HEADERS = {'User-Agent': 'BharatNewsBot/2.0 (+https://github.com/bharat-news)'}


@dataclass
class FetchedArticle:
    title: str
    excerpt: str
    content: str
    category_name: str
    source_type: str
    source_name: str
    source_url: str
    image_url: str
    published_at: datetime


class BaseNewsProvider(Protocol):
    name: str

    def is_configured(self) -> bool: ...

    def fetch(self) -> tuple[list[FetchedArticle], list[str]]: ...


def _parse_struct_time(struct_time) -> datetime:
    if struct_time:
        try:
            ts = calendar.timegm(struct_time)
            return datetime.fromtimestamp(ts, tz=dt_timezone.utc)
        except (TypeError, ValueError, OverflowError):
            pass
    return timezone.now()


def _parse_iso_datetime(value: str | None) -> datetime:
    if not value:
        return timezone.now()
    cleaned = value.strip().replace('Z', '+00:00')
    for fmt in (None, '%Y-%m-%d %H:%M:%S'):
        try:
            dt = datetime.fromisoformat(cleaned) if fmt is None else datetime.strptime(cleaned, fmt)
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt, dt_timezone.utc)
            return dt
        except ValueError:
            continue
    return timezone.now()


def _extract_rss_image(entry, raw_summary: str) -> str:
    for key in ('media_content', 'media_thumbnail'):
        items = entry.get(key) or []
        for item in items:
            url = (item.get('url') or '').strip()
            if url.startswith(('http://', 'https://')):
                return url

    for enclosure in entry.get('enclosures') or []:
        mime = (enclosure.get('type') or '').lower()
        href = (enclosure.get('href') or enclosure.get('url') or '').strip()
        if href.startswith(('http://', 'https://')) and (mime.startswith('image/') or not mime):
            return href

    match = IMG_SRC_RE.search(raw_summary or '')
    if match:
        candidate = match.group(1).strip()
        if candidate.startswith(('http://', 'https://')):
            return candidate

    return ''


def _clean_rss_outlet(feed_name: str, entry) -> str:
    entry_source = entry.get('source') or {}
    if isinstance(entry_source, dict) and entry_source.get('title'):
        candidate = html.unescape(str(entry_source['title'])).strip()
        return candidate[:60]
    short = (feed_name or 'Bharat Wire').split('—')[0].split('|')[0].strip()
    return html.unescape(short)[:60] or 'Bharat Wire'


def _clean_rss_content(raw_html: str, fallback_title: str) -> tuple[str, str]:
    sanitized = sanitize_rich_html(raw_html)
    excerpt = html_to_plain_excerpt(sanitized or fallback_title, max_length=220)
    if not sanitized:
        sanitized = f'<p>{html.escape(excerpt)}</p>'
    elif '<p' not in sanitized.lower():
        sanitized = f'<p>{sanitized}</p>'
    return excerpt, sanitized


class RSSProvider:
    """Fetches articles from active RSSFeedSource records using feedparser."""

    name = 'rss'

    def is_configured(self) -> bool:
        return RSSFeedSource.objects.filter(is_active=True).exists()

    def fetch(self) -> tuple[list[FetchedArticle], list[str]]:
        articles: list[FetchedArticle] = []
        errors: list[str] = []
        limit = getattr(settings, 'NEWS_MAX_ITEMS_PER_FEED', 10)
        timeout = getattr(settings, 'NEWS_SYNC_TIMEOUT_SECONDS', 15)

        feeds = RSSFeedSource.objects.select_related('default_category').filter(is_active=True)
        for feed in feeds:
            try:
                resp = requests.get(feed.feed_url, headers=REQUEST_HEADERS, timeout=timeout)
                resp.raise_for_status()
                parsed = feedparser.parse(resp.content)

                cat_name = feed.default_category.name if feed.default_category else 'General'

                for entry in (parsed.entries or [])[:limit]:
                    raw_title = html.unescape((entry.get('title') or '').strip())
                    link = (entry.get('link') or '').strip()
                    if not raw_title or not link:
                        continue

                    source_name = _clean_rss_outlet(feed.name, entry)
                    title = raw_title
                    if 'news.google.com' in feed.feed_url and ' - ' in raw_title:
                        headline_part, pub_part = raw_title.rsplit(' - ', 1)
                        if headline_part.strip() and pub_part.strip():
                            title = headline_part.strip()
                            source_name = pub_part.strip()[:60]

                    raw_content = ''
                    if entry.get('content'):
                        raw_content = entry['content'][0].get('value', '') or ''
                    if not raw_content:
                        raw_content = entry.get('summary') or entry.get('description') or ''

                    image_url = _extract_rss_image(entry, raw_content)
                    excerpt, clean_body = _clean_rss_content(raw_content, title)
                    pub_dt = _parse_struct_time(entry.get('published_parsed') or entry.get('updated_parsed'))

                    articles.append(
                        FetchedArticle(
                            title=title[:255],
                            excerpt=excerpt,
                            content=clean_body,
                            category_name=cat_name,
                            source_type=Article.SourceType.RSS,
                            source_name=source_name,
                            source_url=link[:1000],
                            image_url=image_url[:1000],
                            published_at=pub_dt,
                        )
                    )

                feed.last_fetched_at = timezone.now()
                feed.save(update_fields=['last_fetched_at'])
            except Exception as exc:
                errors.append(f'{feed.name}: {exc}')

        return articles, errors


class NewsDataProvider:
    """Pre-wired adapter for NewsData.io API (activates when NEWSDATA_API_KEY is set)."""

    name = 'newsdata'
    ENDPOINT = 'https://newsdata.io/api/1/latest'

    def is_configured(self) -> bool:
        return bool(getattr(settings, 'NEWSDATA_API_KEY', '').strip())

    def fetch(self) -> tuple[list[FetchedArticle], list[str]]:
        if not self.is_configured():
            return [], []

        articles: list[FetchedArticle] = []
        errors: list[str] = []
        timeout = getattr(settings, 'NEWS_SYNC_TIMEOUT_SECONDS', 15)

        try:
            resp = requests.get(
                self.ENDPOINT,
                params={
                    'apikey': settings.NEWSDATA_API_KEY,
                    'country': 'in',
                    'language': 'en',
                },
                timeout=timeout,
            )
            resp.raise_for_status()
            payload = resp.json()
            for item in payload.get('results') or []:
                title = html.unescape((item.get('title') or '').strip())
                link = (item.get('link') or '').strip()
                if not title or not link:
                    continue

                raw_desc = (item.get('description') or '').strip()
                raw_content = (item.get('content') or raw_desc or title).strip()
                excerpt, clean_body = _clean_rss_content(raw_desc or raw_content, title)
                categories = item.get('category') or ['General']
                cat_name = str(categories[0]) if categories else 'General'

                articles.append(
                    FetchedArticle(
                        title=title[:255],
                        excerpt=excerpt,
                        content=clean_body,
                        category_name=cat_name,
                        source_type=Article.SourceType.API,
                        source_name=html.unescape(item.get('source_name') or item.get('source_id') or 'NewsData')[:60],
                        source_url=link[:1000],
                        image_url=(item.get('image_url') or '')[:1000],
                        published_at=_parse_iso_datetime(item.get('pubDate')),
                    )
                )
        except Exception as exc:
            errors.append(f'NewsData.io: {exc}')

        return articles, errors


class GNewsProvider:
    """Pre-wired adapter for GNews.io API (activates when GNEWS_API_KEY is set)."""

    name = 'gnews'
    ENDPOINT = 'https://gnews.io/api/v4/top-headlines'

    def is_configured(self) -> bool:
        return bool(getattr(settings, 'GNEWS_API_KEY', '').strip())

    def fetch(self) -> tuple[list[FetchedArticle], list[str]]:
        if not self.is_configured():
            return [], []

        articles: list[FetchedArticle] = []
        errors: list[str] = []
        timeout = getattr(settings, 'NEWS_SYNC_TIMEOUT_SECONDS', 15)

        try:
            resp = requests.get(
                self.ENDPOINT,
                params={
                    'apikey': settings.GNEWS_API_KEY,
                    'country': 'in',
                    'lang': 'en',
                    'max': 10,
                },
                timeout=timeout,
            )
            resp.raise_for_status()
            payload = resp.json()
            for item in payload.get('articles') or []:
                title = html.unescape((item.get('title') or '').strip())
                link = (item.get('url') or '').strip()
                if not title or not link:
                    continue

                raw_desc = (item.get('description') or '').strip()
                raw_content = (item.get('content') or raw_desc or title).strip()
                excerpt, clean_body = _clean_rss_content(raw_desc or raw_content, title)
                src = (item.get('source') or {}).get('name') or 'GNews'

                articles.append(
                    FetchedArticle(
                        title=title[:255],
                        excerpt=excerpt,
                        content=clean_body,
                        category_name='National',
                        source_type=Article.SourceType.API,
                        source_name=html.unescape(str(src))[:60],
                        source_url=link[:1000],
                        image_url=(item.get('image') or '')[:1000],
                        published_at=_parse_iso_datetime(item.get('publishedAt')),
                    )
                )
        except Exception as exc:
            errors.append(f'GNews: {exc}')

        return articles, errors


PROVIDERS: dict[str, BaseNewsProvider] = {
    'rss': RSSProvider(),
    'newsdata': NewsDataProvider(),
    'gnews': GNewsProvider(),
}
