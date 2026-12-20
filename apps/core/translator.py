from concurrent.futures import ThreadPoolExecutor
import html
from html.parser import HTMLParser
import json
import re
import threading

import requests
from requests.adapters import HTTPAdapter
from django.conf import settings
from django.core.cache import cache
from django.db import connections
from django.utils import timezone

from apps.core.i18n import translate_category_name
from apps.core.utils import html_to_plain_excerpt, sanitize_rich_html

DEVANAGARI_RE = re.compile(r'[\u0900-\u097F]')
GOOGLE_TRANSLATE_URL = 'https://translate.googleapis.com/translate_a/single'
BATCH_MARKER = '<901>'
BATCH_SPLIT_RE = re.compile(r'\s*<\s*901\s*>\s*')
WARMUP_LOCK_KEY = 'bn_hi_warmup_lock'

_thread_local = threading.local()


def _get_http_session() -> requests.Session:
    """Return a thread-local keep-alive Session for external translation calls."""
    session = getattr(_thread_local, 'session', None)
    if session is None:
        session = requests.Session()
        adapter = HTTPAdapter(pool_connections=16, pool_maxsize=16)
        session.mount('https://', adapter)
        session.mount('http://', adapter)
        session.headers.update({'User-Agent': 'BharatNewsBot/2.2'})
        _thread_local.session = session
    return session


def is_mostly_hindi(text: str) -> bool:
    if not text:
        return False
    return bool(DEVANAGARI_RE.search(text))


def _translate_via_gemini(texts: list[str], api_key: str) -> list[str] | None:
    if not api_key or not texts:
        return None
    url = f'https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}'
    prompt = (
        'Translate each English news text item in the following JSON array into natural, accurate, concise '
        'Hindi (Devanagari script) suitable for an Indian digital newspaper. Return ONLY a JSON array of strings '
        'matching the exact input length and order.\n\n'
        f'{json.dumps(texts, ensure_ascii=False)}'
    )
    try:
        resp = _get_http_session().post(
            url,
            json={
                'contents': [{'parts': [{'text': prompt}]}],
                'generationConfig': {'responseMimeType': 'application/json', 'temperature': 0.2},
            },
            timeout=12,
        )
        resp.raise_for_status()
        raw_text = (
            resp.json()
            .get('candidates', [{}])[0]
            .get('content', {})
            .get('parts', [{}])[0]
            .get('text', '')
        )
        parsed = json.loads(raw_text)
        if isinstance(parsed, list) and len(parsed) == len(texts):
            return [str(x).strip() for x in parsed]
    except Exception:
        return None
    return None


def _translate_via_google_endpoint(text: str) -> str:
    clean = (text or '').strip()
    if not clean or is_mostly_hindi(clean):
        return clean
    try:
        resp = _get_http_session().get(
            GOOGLE_TRANSLATE_URL,
            params={
                'client': 'gtx',
                'sl': 'en',
                'tl': 'hi',
                'dt': 't',
                'q': clean[:2500],
            },
            timeout=6,
        )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list) and data and isinstance(data[0], list):
            parts = [seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0]]
            joined = ''.join(parts).strip()
            if joined:
                return joined
    except Exception:
        pass
    return ''


def _translate_google_chunk(chunk: list[str]) -> list[str]:
    """Translate a small chunk in one HTTP request via numeric delimiter, falling back safely."""
    if len(chunk) == 1:
        return [_translate_via_google_endpoint(chunk[0])]

    normalized = [re.sub(r'\s+', ' ', item.replace(BATCH_MARKER, ' ')).strip()[:1200] for item in chunk]
    joined = f'\n{BATCH_MARKER}\n'.join(normalized)
    if len(joined) <= 2400:
        translated = _translate_via_google_endpoint(joined)
        if translated:
            parts = [p.strip() for p in BATCH_SPLIT_RE.split(translated)]
            if len(parts) == len(chunk) and all(parts):
                return parts

    with ThreadPoolExecutor(max_workers=min(4, len(chunk))) as pool:
        return list(pool.map(_translate_via_google_endpoint, chunk))


def translate_texts_to_hi(texts: list[str]) -> list[str]:
    """Translate a list of English strings to Hindi cleanly, preserving exact order."""
    if not texts:
        return []
    api_key = (getattr(settings, 'GEMINI_API_KEY', '') or '').strip()
    if api_key:
        gemini_out = _translate_via_gemini(texts, api_key)
        if gemini_out is not None:
            return gemini_out

    results = [''] * len(texts)
    pending: list[tuple[int, str]] = []
    for idx, item in enumerate(texts):
        clean = (item or '').strip()
        if not clean:
            results[idx] = ''
        elif is_mostly_hindi(clean):
            results[idx] = item
        else:
            pending.append((idx, clean))

    if not pending:
        return results

    # Pack pending items into compact chunks (<= ~1800 chars, <= 8 items) to minimize round-trips
    chunks: list[list[tuple[int, str]]] = []
    cur: list[tuple[int, str]] = []
    cur_len = 0
    for idx, val in pending:
        est = len(val) + 10
        if cur and (len(cur) >= 8 or cur_len + est > 1800):
            chunks.append(cur)
            cur = []
            cur_len = 0
        cur.append((idx, val))
        cur_len += est
    if cur:
        chunks.append(cur)

    if len(chunks) == 1:
        chunk_out = _translate_google_chunk([val for _i, val in chunks[0]])
        for (orig_idx, _val), tr in zip(chunks[0], chunk_out):
            results[orig_idx] = tr
        return results

    with ThreadPoolExecutor(max_workers=min(4, len(chunks))) as pool:
        translated_chunks = list(pool.map(lambda ch: _translate_google_chunk([v for _i, v in ch]), chunks))
    for ch, out_list in zip(chunks, translated_chunks):
        for (orig_idx, _val), tr in zip(ch, out_list):
            results[orig_idx] = tr
    return results


def _derive_excerpt_hi(brief_hi: str, max_length: int = 220) -> str:
    """Trim a Hindi brief summary cleanly to excerpt length without breaking words mid-token."""
    clean = (brief_hi or '').strip()
    if len(clean) <= max_length:
        return clean
    clipped = clean[:max_length].rsplit(' ', 1)[0].strip()
    return (clipped or clean[:max_length].strip()) + '...'


class _HtmlSegmentCollector(HTMLParser):
    """Collect text segments and reconstruct HTML preserving safe structure tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tokens: list[tuple[str, str]] = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag_lower = tag.lower()
        if tag_lower in {'script', 'style'}:
            self.skip_depth += 1
            return
        attr_str = ''.join(f' {k}="{html.escape(str(v), quote=True)}"' for k, v in attrs if v is not None)
        self.tokens.append(('tag', f'<{tag_lower}{attr_str}>'))

    def handle_endtag(self, tag):
        tag_lower = tag.lower()
        if tag_lower in {'script', 'style'}:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        self.tokens.append(('tag', f'</{tag_lower}>'))

    def handle_data(self, data):
        if self.skip_depth > 0:
            return
        self.tokens.append(('text', data))


def translate_html_to_hi(raw_html: str) -> str:
    """Translate visible prose inside sanitized HTML into Hindi without corrupting markup."""
    cleaned_source = sanitize_rich_html(raw_html or '')
    if not cleaned_source:
        return ''

    parser = _HtmlSegmentCollector()
    parser.feed(cleaned_source)
    parser.close()

    translatable_indices: list[int] = []
    translatable_strings: list[str] = []
    for idx, (kind, value) in enumerate(parser.tokens):
        if kind == 'text' and value.strip() and len(translatable_strings) < 24:
            translatable_indices.append(idx)
            translatable_strings.append(value.strip())

    if not translatable_strings:
        return ''

    translated = translate_texts_to_hi(translatable_strings)
    if not any(translated):
        return ''

    out_tokens = list(parser.tokens)
    for token_idx, translated_val in zip(translatable_indices, translated):
        if translated_val:
            orig_val = out_tokens[token_idx][1]
            leading = orig_val[: len(orig_val) - len(orig_val.lstrip())]
            trailing = orig_val[len(orig_val.rstrip()) :]
            out_tokens[token_idx] = ('text', f'{leading}{html.escape(translated_val)}{trailing}')

    rebuilt = ''.join(val for _kind, val in out_tokens)
    return sanitize_rich_html(rebuilt)


def compute_article_hindi_updates(article, include_body: bool = False) -> dict:
    """
    Compute missing Hindi translations for an Article without touching the database.
    Returns a dict of field updates ready for main-thread persistence.
    """
    orig_excerpt = (article.excerpt or '').strip()
    orig_brief = (article.brief_summary or '').strip()

    need_title = not (article.title_hi or '').strip()
    need_excerpt = bool(orig_excerpt) and not (article.excerpt_hi or '').strip()
    need_brief = bool(orig_brief) and not (article.brief_summary_hi or '').strip()
    need_body = include_body and bool((article.content or '').strip()) and not (article.content_hi or '').strip()

    if not any((need_title, need_excerpt, need_brief, need_body)):
        return {}

    updates: dict = {}

    # Avoid duplicate translation calls when excerpt shares its prefix with brief_summary
    excerpt_prefix_match = bool(
        orig_excerpt
        and orig_brief
        and orig_brief.startswith(orig_excerpt.rstrip('.'))
    )
    if need_excerpt and not need_brief and (article.brief_summary_hi or '').strip() and excerpt_prefix_match:
        updates['excerpt_hi'] = _derive_excerpt_hi(article.brief_summary_hi)
        need_excerpt = False

    batch_keys: list[str] = []
    batch_inputs: list[str] = []
    if need_title:
        batch_keys.append('title_hi')
        batch_inputs.append(article.title)
    if need_brief:
        batch_keys.append('brief_summary_hi')
        batch_inputs.append(orig_brief)
    if need_excerpt and not (need_brief and excerpt_prefix_match):
        batch_keys.append('excerpt_hi')
        batch_inputs.append(orig_excerpt)

    if batch_inputs:
        translated = translate_texts_to_hi(batch_inputs)
        for key, val in zip(batch_keys, translated):
            if val:
                limit = 400 if key == 'title_hi' else (600 if key == 'brief_summary_hi' else None)
                updates[key] = val[:limit] if limit else val

    if need_excerpt and 'excerpt_hi' not in updates and updates.get('brief_summary_hi'):
        updates['excerpt_hi'] = _derive_excerpt_hi(updates['brief_summary_hi'])

    if need_body:
        hi_html = translate_html_to_hi(article.content)
        if hi_html:
            updates['content_hi'] = hi_html

    return updates


def persist_article_hindi_updates(article, updates: dict) -> bool:
    """Persist computed Hindi updates on the caller thread and mirror onto `article`."""
    if not updates:
        return False
    from apps.news.models import Article

    now = timezone.now()
    payload = dict(updates)
    payload['hindi_translated_at'] = now
    for key, val in payload.items():
        setattr(article, key, val)
    Article.objects.filter(pk=article.pk).update(**payload)
    return True


def ensure_article_hindi(article, include_body: bool = False) -> bool:
    """Populate cached Hindi fields on an Article record when missing."""
    updates = compute_article_hindi_updates(article, include_body=include_body)
    return persist_article_hindi_updates(article, updates)


def translate_pending_articles(articles, *, include_body: bool = False, max_workers: int = 6) -> int:
    """Translate multiple articles concurrently via keep-alive HTTP and persist on caller thread."""
    items = [a for a in articles if a is not None]
    if not items:
        return 0

    if len(items) == 1:
        return 1 if ensure_article_hindi(items[0], include_body=include_body) else 0

    workers = 1 if getattr(settings, 'TESTING', False) else min(max_workers, len(items))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(
            pool.map(
                lambda art: (art, compute_article_hindi_updates(art, include_body=include_body)),
                items,
            )
        )

    updated = 0
    for art, updates in results:
        if persist_article_hindi_updates(art, updates):
            updated += 1
    return updated


def _needs_summary_hindi(article, translate_body: bool = False) -> bool:
    missing_title = not (article.title_hi or '').strip()
    missing_brief = bool((article.brief_summary or '').strip()) and not (article.brief_summary_hi or '').strip()
    missing_body = translate_body and bool((article.content or '').strip()) and not (article.content_hi or '').strip()
    return missing_title or missing_brief or missing_body


def _run_hindi_warmup(priority_ids: list[int], limit: int) -> None:
    from apps.news.models import Article

    try:
        pending: list[Article] = []
        seen: set[int] = set()
        if priority_ids:
            by_pk = Article.objects.published().in_bulk(priority_ids)
            for pk in priority_ids:
                art = by_pk.get(pk)
                if art is not None and _needs_summary_hindi(art):
                    pending.append(art)
                    seen.add(pk)

        remaining = max(0, limit - len(pending))
        if remaining > 0:
            extra = (
                Article.objects.published()
                .filter(title_hi='')
                .exclude(pk__in=seen)
                .order_by('-published_at', '-id')[:remaining]
            )
            pending.extend(extra)

        if pending:
            translate_pending_articles(pending, include_body=False, max_workers=6)
    finally:
        cache.delete(WARMUP_LOCK_KEY)
        connections.close_all()


def trigger_background_hindi_warmup(priority_ids: list[int] | None = None, *, limit: int = 40) -> bool:
    """Kick off a non-blocking daemon thread to populate cached Hindi summaries in SQLite/Postgres."""
    if (
        getattr(settings, 'TESTING', False)
        or not getattr(settings, 'AUTO_TRANSLATE_ON_VIEW', True)
        or not getattr(settings, 'ALLOW_BACKGROUND_THREADS', True)
    ):
        return False
    if not cache.add(WARMUP_LOCK_KEY, '1', timeout=180):
        return False

    ids_snapshot = list(dict.fromkeys(int(pk) for pk in (priority_ids or []) if pk))
    thread = threading.Thread(
        target=_run_hindi_warmup,
        args=(ids_snapshot, limit),
        name='bharat-news-hi-warmup',
        daemon=True,
    )
    thread.start()
    return True


def apply_display_language(article, lang: str, include_body: bool = False) -> None:
    """Attach transient localized display attributes onto an Article object."""
    use_hi = lang == 'hi' and bool((article.title_hi or '').strip())
    article._display_title = article.title_hi if use_hi else article.title
    article._display_excerpt = (
        article.excerpt_hi if (use_hi and (article.excerpt_hi or '').strip()) else article.excerpt
    )
    article._display_brief_summary = (
        article.brief_summary_hi
        if (use_hi and (article.brief_summary_hi or '').strip())
        else article.brief_summary
    )
    article._display_content = (
        article.content_hi
        if (include_body and use_hi and (article.content_hi or '').strip())
        else article.content
    )
    article._display_category_name = translate_category_name(article.category.name, lang)
    article._display_lang = 'hi' if use_hi else 'en'
    if include_body:
        plain = html_to_plain_excerpt(article._display_content, max_length=3500)
        if use_hi and (article.content_hi or '').strip():
            article._display_audio_script = f'{article._display_title}. स्रोत {article.source_name}. {plain}'
        else:
            article._display_audio_script = f'{article._display_title}. Reported by {article.source_name}. {plain}'
    else:
        summary = article._display_brief_summary or article._display_excerpt
        if use_hi:
            article._display_audio_script = f'{article._display_title}. स्रोत {article.source_name}. {summary}'
        else:
            article._display_audio_script = f'{article._display_title}. Reported by {article.source_name}. {summary}'


def localize_articles(
    articles,
    lang: str,
    *,
    translate_body: bool = False,
    max_live_translations: int = 10,
    blocking: bool = True,
) -> int:
    """
    Ensure visible articles have Hindi translations cached (or enqueue non-blocking warmup
    when `blocking=False`), then attach transient `display_*` attributes consistently.
    Returns count of items still missing Hindi cache when `lang == 'hi'`.
    """
    items = [a for a in articles if a is not None]
    if not items:
        return 0

    unique_by_pk = {}
    for a in items:
        if a.pk not in unique_by_pk:
            unique_by_pk[a.pk] = a

    unique_items = list(unique_by_pk.values())
    pending = [a for a in unique_items if _needs_summary_hindi(a, translate_body=translate_body)] if lang == 'hi' else []

    can_auto_translate = (
        lang == 'hi'
        and getattr(settings, 'AUTO_TRANSLATE_ON_VIEW', True)
        and not getattr(settings, 'TESTING', False)
    )

    if pending and can_auto_translate:
        if blocking:
            translate_pending_articles(pending[:max_live_translations], include_body=translate_body, max_workers=4)
        else:
            trigger_background_hindi_warmup([a.pk for a in pending[:max_live_translations]])

    for a in items:
        src = unique_by_pk.get(a.pk, a)
        a.title_hi = src.title_hi
        a.excerpt_hi = src.excerpt_hi
        a.brief_summary_hi = src.brief_summary_hi
        a.content_hi = src.content_hi
        apply_display_language(a, lang, include_body=translate_body)

    if lang != 'hi':
        return 0
    return sum(1 for a in unique_items if _needs_summary_hindi(a, translate_body=translate_body))
