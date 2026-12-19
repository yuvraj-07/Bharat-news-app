from pathlib import Path

from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError

from apps.core.i18n import get_active_lang, get_ui_strings, translate_category_name
from apps.core.models import SiteSettings
from apps.news.models import Article, Category


def _get_asset_version() -> str:
    paths = [
        Path(settings.BASE_DIR) / 'static' / 'css' / 'bharat.css',
        Path(settings.BASE_DIR) / 'static' / 'js' / 'bharat-audio.js',
    ]
    mtimes = []
    for path in paths:
        try:
            mtimes.append(int(path.stat().st_mtime))
        except OSError:
            continue
    return str(max(mtimes)) if mtimes else '1'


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
