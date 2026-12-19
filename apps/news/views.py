import re

from django.core.paginator import Paginator
from django.db.models import F, Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from apps.news.models import Article, Category

SPOTLIGHT_ORDER = ['National', 'World', 'Technology', 'Business', 'Sports']
BOT_UA_RE = re.compile(r'bot|crawl|spider|slurp|curl|wget|python-requests', re.IGNORECASE)


def _build_spotlights(excluded_ids: set[int]) -> list[dict]:
    """Fetch recent stories in a single query and group up to 4 category spotlights."""
    pool = list(
        Article.objects.published()
        .with_source_counts()
        .exclude(pk__in=excluded_ids)[:120]
    )
    by_cat_name: dict[str, list[Article]] = {}
    cat_objs: dict[str, Category] = {}
    for item in pool:
        cat_name = item.category.name
        cat_objs[cat_name] = item.category
        bucket = by_cat_name.setdefault(cat_name, [])
        if len(bucket) < 3:
            bucket.append(item)

    ordered_names = [n for n in SPOTLIGHT_ORDER if n in by_cat_name] + sorted(
        n for n in by_cat_name if n not in SPOTLIGHT_ORDER
    )

    spotlights = []
    for name in ordered_names:
        items = by_cat_name[name]
        if len(items) >= 2:
            spotlights.append(
                {
                    'category': cat_objs[name],
                    'lead': items[0],
                    'links': items[1:3],
                }
            )
        if len(spotlights) == 4:
            break
    return spotlights


def _render_feed(request, active_category: Category | None = None):
    q = (request.GET.get('q') or '').strip()
    verified_only = request.GET.get('verified') == '1'

    if active_category is None:
        cat_param = (request.GET.get('category') or '').strip()
        if cat_param:
            active_category = (
                Category.objects.filter(slug__iexact=cat_param).first()
                or Category.objects.filter(name__iexact=cat_param).first()
            )

    base_qs = Article.objects.published().with_source_counts()

    verified_qs = base_qs.filter(
        verification_status__in=[
            Article.VerificationStatus.MULTI_SOURCE,
            Article.VerificationStatus.VERIFIED_TRUE,
        ]
    )

    ticker_source = verified_qs if verified_only else base_qs.filter(credibility_score__gte=50).exclude(
        verification_status__in=[
            Article.VerificationStatus.DISPUTED,
            Article.VerificationStatus.MISLEADING,
        ]
    )
    breaking_items = list(
        ticker_source.order_by('-is_breaking', '-published_at', '-id')[:8]
    )
    trending_source = verified_qs if verified_only else base_qs
    trending_items = list(
        trending_source.order_by('-views_count', '-published_at', '-id')[:5]
    )

    page_number = request.GET.get('page', '1')
    try:
        is_page_one = int(page_number) <= 1
    except ValueError:
        is_page_one = True

    hero_items = []
    spotlights = []
    feed_qs = verified_qs if verified_only else base_qs

    if active_category is not None:
        feed_qs = feed_qs.filter(category=active_category)
    if q:
        feed_qs = feed_qs.search(q)

    if not q and active_category is None and not verified_only and is_page_one:
        hero_items = list(
            base_qs.order_by('-is_featured', '-published_at', '-id')[:1]
        )
        hero_ids = {a.pk for a in hero_items}
        if hero_items and base_qs.count() > len(hero_items):
            feed_qs = feed_qs.exclude(pk__in=hero_ids)
        spotlights = _build_spotlights(hero_ids)

    paginator = Paginator(feed_qs, 12)
    page_obj = paginator.get_page(page_number)
    daily_briefing_items = [
        {
            'title': item.title,
            'text': f'{item.title}. {item.brief_summary or item.excerpt}',
        }
        for item in trending_items
    ]

    context = {
        'q': q,
        'verified_only': verified_only,
        'active_category': active_category,
        'breaking_items': breaking_items,
        'trending_items': trending_items,
        'daily_briefing_items': daily_briefing_items,
        'lead_story': hero_items[0] if hero_items else None,
        'spotlights': spotlights,
        'page_obj': page_obj,
        'total_count': paginator.count,
    }

    if request.headers.get('HX-Request') == 'true':
        return render(request, 'news/partials/feed_section.html', context)
    return render(request, 'news/home.html', context)


def home(request):
    return _render_feed(request)


def category_feed(request, slug: str):
    category = get_object_or_404(Category, slug=slug)
    return _render_feed(request, active_category=category)


def briefs_view(request):
    """Inshorts-style 60-Second Briefs deck with continuous audio briefing queue."""
    cat_slug = (request.GET.get('category') or '').strip()
    verified_only = request.GET.get('verified') == '1'
    active_category = Category.objects.filter(slug__iexact=cat_slug).first() if cat_slug else None

    qs = (
        Article.objects.published()
        .with_source_counts()
        .prefetch_related(
            Prefetch(
                'cluster__articles',
                queryset=Article.objects.published(),
                to_attr='published_cluster_articles',
            )
        )
    )
    if active_category is not None:
        qs = qs.filter(category=active_category)
    if verified_only:
        qs = qs.filter(
            verification_status__in=[
                Article.VerificationStatus.MULTI_SOURCE,
                Article.VerificationStatus.VERIFIED_TRUE,
            ]
        )

    briefs = list(qs[:24])
    for item in briefs:
        if item.cluster and hasattr(item.cluster, 'published_cluster_articles'):
            item.other_coverage = [
                sib for sib in item.cluster.published_cluster_articles if sib.pk != item.pk
            ]
        else:
            item.other_coverage = []

    return render(
        request,
        'news/briefs.html',
        {
            'briefs': briefs,
            'active_category': active_category,
            'verified_only': verified_only,
        },
    )


def article_detail(request, slug: str):
    article = get_object_or_404(
        Article.objects.select_related('category', 'author', 'cluster'),
        slug=slug,
    )
    is_preview = False
    if article.status != Article.Status.PUBLISHED:
        if request.user.is_authenticated and request.user.is_staff and request.GET.get('preview') == '1':
            is_preview = True
        else:
            raise Http404('Article not found.')

    if not is_preview:
        ua = request.META.get('HTTP_USER_AGENT', '')
        if not BOT_UA_RE.search(ua):
            viewed = list(request.session.get('viewed_articles', []))
            if article.pk not in viewed:
                Article.objects.filter(pk=article.pk).update(views_count=F('views_count') + 1)
                article.views_count += 1
                viewed = (viewed + [article.pk])[-100:]
                request.session['viewed_articles'] = viewed

    coverage_siblings = []
    if article.cluster_id:
        coverage_siblings = list(
            Article.objects.published()
            .filter(cluster_id=article.cluster_id)
            .exclude(pk=article.pk)
        )

    fact_check_lines = [
        line.strip().lstrip('•').strip()
        for line in (article.fact_check_notes or '').splitlines()
        if line.strip()
    ]

    related_articles = list(
        Article.objects.published()
        .with_source_counts()
        .filter(category=article.category)
        .exclude(pk=article.pk)[:3]
    )

    return render(
        request,
        'news/article_detail.html',
        {
            'article': article,
            'is_preview': is_preview,
            'coverage_siblings': coverage_siblings,
            'fact_check_lines': fact_check_lines,
            'related_articles': related_articles,
        },
    )
