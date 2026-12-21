from functools import lru_cache
import hashlib
from pathlib import Path

from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError

from apps.core.i18n import get_active_lang, get_ui_strings, translate_category_name
from apps.core.models import SiteSettings
from apps.news.models import Article, Category


@lru_cache(maxsize=1)
def _cached_asset_digest() -> str:
    paths = (
        Path(settings.BASE_DIR) / 'static' / 'css' / 'bharat.css',
        Path(settings.BASE_DIR) / 'static' / 'js' / 'bharat-audio.js',
        Path(settings.BASE_DIR) / 'static' / 'js' / 'htmx.min.js',
    )
    digest = hashlib.sha256()
    for path in paths:
        try:
            digest.update(path.read_bytes())
        except OSError:
            continue
    return digest.hexdigest()[:10]


def _get_asset_version() -> str:
    if settings.DEBUG:
        _cached_asset_digest.cache_clear()
    return _cached_asset_digest()


def site_context(request):
    """Inject singleton site branding, active categories, active language, and asset version."""
    lang = get_active_lang(request)
    try:
        site_settings = SiteSettings.load()
        nav_categories = list(
            Category.objects.filter(articles__status=Article.Status.PUBLISHED)
            .distinct()
            .order_by('name')
        )
    except (OperationalError, ProgrammingError):
        site_settings = SiteSettings(
            site_name='Bharat News',
            tagline='India • World • Business • Technology • Sports',
            primary_color='#e31e24',
            secondary_color='#111827',
        )
        nav_categories = []

    for cat in nav_categories:
        cat.display_name = translate_category_name(cat.name, lang)

    return {
        'site_settings': site_settings,
        'nav_categories': nav_categories,
        'asset_version': _get_asset_version(),
        'lang': lang,
        't': get_ui_strings(lang),
    }
