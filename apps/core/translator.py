from concurrent.futures import ThreadPoolExecutor
import html
from html.parser import HTMLParser
import json
import re

import requests
from django.conf import settings
from django.utils import timezone

from apps.core.i18n import translate_category_name
from apps.core.utils import html_to_plain_excerpt, sanitize_rich_html

DEVANAGARI_RE = re.compile(r'[\u0900-\u097F]')
GOOGLE_TRANSLATE_URL = 'https://translate.googleapis.com/translate_a/single'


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
        resp = requests.post(
            url,
            json={
                'contents': [{'parts': [{'text': prompt}]}],
                'generationConfig': {'responseMimeType': 'application/json', 'temperature': 0.2},
            },
            timeout=10,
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
        resp = requests.get(
            GOOGLE_TRANSLATE_URL,
            params={
                'client': 'gtx',
                'sl': 'en',
                'tl': 'hi',
                'dt': 't',
                'q': clean[:2500],
            },
            headers={'User-Agent': 'BharatNewsBot/2.2'},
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


def translate_texts_to_hi(texts: list[str]) -> list[str]:
    """Translate a small list of English strings to Hindi cleanly, preserving order."""
    if not texts:
        return []
    api_key = (getattr(settings, 'GEMINI_API_KEY', '') or '').strip()
    if api_key:
        gemini_out = _translate_via_gemini(texts, api_key)
        if gemini_out is not None:
            return gemini_out

    results: list[str] = []
    for item in texts:
        if not (item or '').strip():
            results.append('')
        elif is_mostly_hindi(item):
            results.append(item)
        else:
            results.append(_translate_via_google_endpoint(item))
    return results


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

    rebuilt = ''.join(val if kind == 'tag' else val for kind, val in out_tokens)
    return sanitize_rich_html(rebuilt)


def compute_article_hindi_updates(article, include_body: bool = False) -> dict:
    """
    Compute missing Hindi translations for an Article without touching the database.
    Returns a dict of field updates ready for main-thread persistence.
    """
    need_title = not (article.title_hi or '').strip()
    need_excerpt = bool((article.excerpt or '').strip()) and not (article.excerpt_hi or '').strip()
    need_brief = bool((article.brief_summary or '').strip()) and not (article.brief_summary_hi or '').strip()
    need_body = include_body and bool((article.content or '').strip()) and not (article.content_hi or '').strip()

    if not any((need_title, need_excerpt, need_brief, need_body)):
        return {}

    updates: dict = {}
    batch_keys: list[str] = []
    batch_inputs: list[str] = []
    if need_title:
        batch_keys.append('title_hi')
        batch_inputs.append(article.title)
    if need_excerpt:
        batch_keys.append('excerpt_hi')
        batch_inputs.append(article.excerpt)
    if need_brief:
        batch_keys.append('brief_summary_hi')
        batch_inputs.append(article.brief_summary)

    if batch_inputs:
        translated = translate_texts_to_hi(batch_inputs)
        for key, val in zip(batch_keys, translated):
            if val:
                limit = 400 if key == 'title_hi' else (600 if key == 'brief_summary_hi' else None)
                cleaned = val[:limit] if limit else val
                updates[key] = cleaned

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
) -> None:
    """
    Ensure visible articles have Hindi translations cached (when lang='hi' and enabled),
    then populate transient `display_*` attributes consistently across all entries.
    """
    items = [a for a in articles if a is not None]
    if not items:
        return

    unique_by_pk = {}
    for a in items:
        if a.pk not in unique_by_pk:
            unique_by_pk[a.pk] = a

    unique_items = list(unique_by_pk.values())

    should_translate = (
        lang == 'hi'
        and getattr(settings, 'AUTO_TRANSLATE_ON_VIEW', True)
        and not getattr(settings, 'TESTING', False)
    )

    if should_translate:
        pending = [
            a
            for a in unique_items
            if not (a.title_hi or '').strip()
            or (translate_body and not (a.content_hi or '').strip())
        ][:max_live_translations]

        if pending:
            if len(pending) == 1:
                ensure_article_hindi(pending[0], include_body=translate_body)
            else:
                with ThreadPoolExecutor(max_workers=min(4, len(pending))) as pool:
                    results = list(
                        pool.map(
                            lambda art: (art, compute_article_hindi_updates(art, include_body=translate_body)),
                            pending,
                        )
                    )
                for art, updates in results:
                    persist_article_hindi_updates(art, updates)

    for a in items:
        src = unique_by_pk.get(a.pk, a)
        a.title_hi = src.title_hi
        a.excerpt_hi = src.excerpt_hi
        a.brief_summary_hi = src.brief_summary_hi
        a.content_hi = src.content_hi
        apply_display_language(a, lang, include_body=translate_body)
