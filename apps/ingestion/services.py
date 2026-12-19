from django.db import IntegrityError

from apps.ingestion.models import SyncLog
from apps.ingestion.providers import PROVIDERS, FetchedArticle
from apps.news.models import Article, Category
from apps.news.services import cluster_and_score_article

CATEGORY_ALIASES = {
    'top': 'National',
    'india': 'National',
    'nation': 'National',
    'national': 'National',
    'world': 'World',
    'international': 'World',
    'business': 'Business',
    'finance': 'Business',
    'economy': 'Business',
    'tech': 'Technology',
    'technology': 'Technology',
    'sports': 'Sports',
    'sport': 'Sports',
    'cricket': 'Sports',
    'entertainment': 'Entertainment',
    'lifestyle': 'Entertainment',
    'politics': 'Politics',
    'health': 'Health',
    'science': 'Education',
    'education': 'Education',
    'general': 'General',
}


def _resolve_category(raw_name: str, cache: dict[str, Category]) -> Category:
    key = (raw_name or '').strip().lower()
    canonical = CATEGORY_ALIASES.get(key, (raw_name or '').strip().title() or 'General')
    if canonical.lower() in cache:
        return cache[canonical.lower()]

    cat = Category.objects.filter(name__iexact=canonical).first()
    if cat is None:
        cat = cache.get('general') or Category.get_default_general()
    cache[cat.name.lower()] = cat
    return cat


def sync_news(provider_key: str = 'all') -> SyncLog:
    """
    Fetch articles from configured providers, deduplicate by source_url/title,
    auto-publish them into PostgreSQL/SQLite, and record a SyncLog entry.
    """
    selected = (
        list(PROVIDERS.values())
        if provider_key == 'all'
        else ([PROVIDERS[provider_key]] if provider_key in PROVIDERS else [])
    )

    fetched_items: list[FetchedArticle] = []
    errors: list[str] = []

    if not selected:
        errors.append(f'Unknown provider "{provider_key}".')

    for provider in selected:
        if not provider.is_configured():
            continue
        items, provider_errors = provider.fetch()
        fetched_items.extend(items)
        errors.extend(provider_errors)

    existing_urls = set(
        Article.objects.exclude(source_url__isnull=True).values_list('source_url', flat=True)
    )
    existing_source_titles = {
        ((src or '').strip().lower(), (ttl or '').strip().lower())
        for src, ttl in Article.objects.order_by('-id').values_list('source_name', 'title')[:1000]
    }
    category_cache = {c.name.lower(): c for c in Category.objects.all()}

    inserted = 0
    skipped = 0

    for item in fetched_items:
        dedupe_key = (item.source_name.strip().lower(), item.title.strip().lower())
        if item.source_url in existing_urls or dedupe_key in existing_source_titles:
            skipped += 1
            continue

        category = _resolve_category(item.category_name, category_cache)
        try:
            created = Article.objects.create(
                title=item.title,
                category=category,
                excerpt=item.excerpt,
                content=item.content,
                external_image_url=item.image_url,
                source_type=item.source_type,
                source_name=item.source_name,
                source_url=item.source_url,
                status=Article.Status.PUBLISHED,
                published_at=item.published_at,
            )
            cluster_and_score_article(created)
            existing_urls.add(item.source_url)
            existing_source_titles.add(dedupe_key)
            inserted += 1
        except IntegrityError:
            skipped += 1
        except Exception as exc:
            errors.append(f'Insert error ({item.title[:40]}): {exc}')

    if errors and inserted == 0 and not fetched_items:
        status = SyncLog.Status.FAILED
    elif errors:
        status = SyncLog.Status.PARTIAL
    else:
        status = SyncLog.Status.SUCCESS

    return SyncLog.objects.create(
        provider=provider_key,
        status=status,
        fetched_count=len(fetched_items),
        inserted_count=inserted,
        skipped_duplicates=skipped,
        error_message='\n'.join(errors),
    )
