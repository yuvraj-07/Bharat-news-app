from functools import wraps

from django.conf import settings as django_settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.core.models import SiteSettings
from apps.core.translator import trigger_background_hindi_warmup
from apps.core.utils import get_client_ip, html_to_plain_excerpt, sanitize_rich_html
from apps.dashboard.forms import (
    ArticleForm,
    CategoryForm,
    LoginForm,
    RSSFeedSourceForm,
    SiteSettingsForm,
    StaffCreateForm,
)
from apps.ingestion.models import RSSFeedSource, SyncLog
from apps.ingestion.providers import PROVIDERS
from apps.ingestion.services import sync_news
from apps.news.models import Article, Category
from apps.news.services import (
    cluster_all_published,
    cluster_and_score_article,
    recompute_cluster_scores,
)

User = get_user_model()
MAX_LOGIN_ATTEMPTS = 5
MAX_IP_LOGIN_ATTEMPTS = 15
LOGIN_LOCKOUT_SECONDS = 600


def _safe_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_next_url(request, fallback: str) -> str:
    candidate = (request.POST.get('next') or '').strip()
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return fallback


def staff_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated or not request.user.is_staff:
            return redirect('dashboard:login')
        return view_func(request, *args, **kwargs)

    return _wrapped


def login_view(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect('dashboard:index')

    form = LoginForm(request.POST or None)
    error = ''

    if request.method == 'POST' and form.is_valid():
        username = form.cleaned_data['username'].strip()
        password = form.cleaned_data['password']
        ip = get_client_ip(request)
        user_key = f'bn_login_user:{username.lower()}'
        ip_key = f'bn_login_ip:{ip}'
        user_attempts = cache.get(user_key, 0)
        ip_attempts = cache.get(ip_key, 0)

        if user_attempts >= MAX_LOGIN_ATTEMPTS or ip_attempts >= MAX_IP_LOGIN_ATTEMPTS:
            error = 'Too many failed sign-in attempts. Please wait 10 minutes before trying again.'
        else:
            user = authenticate(request, username=username, password=password)
            if user is not None and user.is_staff and user.is_active:
                cache.delete(user_key)
                cache.delete(ip_key)
                login(request, user)
                return redirect('dashboard:index')
            cache.set(user_key, user_attempts + 1, timeout=LOGIN_LOCKOUT_SECONDS)
            cache.set(ip_key, ip_attempts + 1, timeout=LOGIN_LOCKOUT_SECONDS)
            error = 'Invalid username or password.'

    return render(request, 'dashboard/login.html', {'form': form, 'error': error})


@require_POST
def logout_view(request):
    logout(request)
    return redirect('dashboard:login')


@staff_required
def dashboard_home(request):
    stats = {
        'total': Article.objects.count(),
        'published': Article.objects.filter(status=Article.Status.PUBLISHED).count(),
        'drafts': Article.objects.filter(status=Article.Status.DRAFT).count(),
        'hidden': Article.objects.filter(status=Article.Status.HIDDEN).count(),
        'synced': Article.objects.exclude(source_type=Article.SourceType.MANUAL).count(),
    }
    recent_articles = Article.objects.select_related('category', 'author').order_by('-id')[:15]
    latest_sync = SyncLog.objects.first()

    return render(
        request,
        'dashboard/index.html',
        {
            'stats': stats,
            'recent_articles': recent_articles,
            'latest_sync': latest_sync,
        },
    )


@staff_required
def news_list(request):
    q = (request.GET.get('q') or '').strip()
    status = (request.GET.get('status') or '').strip()
    source_type = (request.GET.get('source_type') or '').strip()
    cat_id = (request.GET.get('category') or '').strip()

    qs = Article.objects.select_related('category', 'author').order_by('-id')
    if q:
        qs = qs.search(q)
    if status in {Article.Status.DRAFT, Article.Status.PUBLISHED, Article.Status.HIDDEN}:
        qs = qs.filter(status=status)
    if source_type in {Article.SourceType.MANUAL, Article.SourceType.API, Article.SourceType.RSS}:
        qs = qs.filter(source_type=source_type)
    if cat_id.isdigit():
        qs = qs.filter(category_id=int(cat_id))

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get('page', '1'))

    return render(
        request,
        'dashboard/news_list.html',
        {
            'page_obj': page_obj,
            'categories': Category.objects.order_by('name'),
            'q': q,
            'status': status,
            'source_type': source_type,
            'cat_id': cat_id,
        },
    )


@staff_required
def news_edit(request, pk: int | None = None):
    article = get_object_or_404(Article, pk=pk) if pk else None
    old_image = article.image if article else None
    old_title = article.title if article else None
    old_content = article.content if article else ''
    old_title_hi = article.title_hi if article else ''
    old_brief_hi = article.brief_summary_hi if article else ''
    old_content_hi = article.content_hi if article else ''
    old_auto_excerpt = html_to_plain_excerpt(old_content, max_length=220) if old_content else ''
    old_auto_brief = html_to_plain_excerpt(old_content, max_length=360) if old_content else ''

    if request.method == 'POST':
        form = ArticleForm(request.POST, request.FILES, instance=article)
        if form.is_valid():
            saved = form.save(commit=False)
            if not saved.pk:
                saved.author = request.user
                saved.source_type = Article.SourceType.MANUAL
                saved.source_name = SiteSettings.load().site_name

            if old_title is not None and saved.title != old_title and saved.title_hi == old_title_hi:
                saved.title_hi = ''
                saved.hindi_translated_at = None

            if old_content and saved.content != old_content:
                if (saved.excerpt or '').strip() == old_auto_excerpt:
                    saved.excerpt = ''
                if (saved.brief_summary or '').strip() == old_auto_brief:
                    saved.brief_summary = ''
                saved.excerpt_hi = ''
                if saved.brief_summary_hi == old_brief_hi:
                    saved.brief_summary_hi = ''
                if saved.content_hi == old_content_hi:
                    saved.content_hi = ''
                saved.hindi_translated_at = None

            if form.cleaned_data.get('remove_image') and old_image:
                old_image.delete(save=False)
                saved.image = None
            elif 'image' in request.FILES and old_image and old_image != saved.image:
                old_image.delete(save=False)

            if saved.pk and form.cleaned_data.get('regenerate_slug'):
                saved.regenerate_slug()

            saved.save()
            cluster_and_score_article(
                saved,
                force_rematch=(old_title is not None and old_title != saved.title),
            )
            if saved.status == Article.Status.PUBLISHED and not (saved.title_hi and saved.brief_summary_hi):
                trigger_background_hindi_warmup([saved.pk], limit=10)
            messages.success(request, 'Article saved successfully.')
            if request.POST.get('action') == 'save_preview':
                return redirect(f'{saved.get_absolute_url()}?preview=1')
            return redirect('dashboard:news_list')
    else:
        form = ArticleForm(instance=article)

    editor_html = sanitize_rich_html(form['content'].value() or '')
    return render(
        request,
        'dashboard/news_edit.html',
        {'form': form, 'article': article, 'editor_html': editor_html},
    )


@staff_required
@require_POST
def news_delete(request, pk: int):
    article = get_object_or_404(Article, pk=pk)
    old_cluster = article.cluster
    article.delete()
    if old_cluster is not None:
        recompute_cluster_scores(old_cluster)
    messages.success(request, 'Article deleted permanently.')
    return redirect(_safe_next_url(request, 'dashboard:news_list'))


@staff_required
@require_POST
def news_toggle_status(request, pk: int):
    article = get_object_or_404(Article, pk=pk)
    new_status = request.POST.get('status')
    if new_status in {Article.Status.PUBLISHED, Article.Status.DRAFT, Article.Status.HIDDEN}:
        article.status = new_status
        article.save()
        cluster_and_score_article(article)
        if new_status == Article.Status.PUBLISHED and not (article.title_hi and article.brief_summary_hi):
            trigger_background_hindi_warmup([article.pk], limit=10)
        messages.success(request, f'"{article.title[:45]}" marked as {new_status}.')
    return redirect(_safe_next_url(request, 'dashboard:news_list'))


@staff_required
def categories_view(request):
    edit_id = request.GET.get('edit', '')
    edit_obj = get_object_or_404(Category, pk=int(edit_id)) if edit_id.isdigit() else None

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add':
            form = CategoryForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, 'Category added.')
                return redirect('dashboard:categories')
            messages.error(request, next(iter(form.errors.values()))[0])
        elif action == 'edit':
            target = get_object_or_404(Category, pk=_safe_int(request.POST.get('id')))
            form = CategoryForm(request.POST, instance=target)
            if form.is_valid():
                form.save()
                messages.success(request, 'Category updated.')
                return redirect('dashboard:categories')
            messages.error(request, next(iter(form.errors.values()))[0])
        elif action == 'delete':
            target = get_object_or_404(Category, pk=_safe_int(request.POST.get('id')))
            if target.is_protected or target.name.lower() == 'general':
                messages.error(request, 'The default General category is protected and cannot be deleted.')
            else:
                with transaction.atomic():
                    fallback = Category.get_default_general()
                    Article.objects.filter(category=target).update(category=fallback)
                    RSSFeedSource.objects.filter(default_category=target).update(default_category=fallback)
                    target.delete()
                messages.success(request, f'Category deleted; existing stories moved to {fallback.name}.')
            return redirect('dashboard:categories')

    categories = Category.objects.annotate(news_count=Count('articles')).order_by('name')
    return render(
        request,
        'dashboard/categories.html',
        {
            'categories': categories,
            'edit_obj': edit_obj,
        },
    )


@staff_required
def sync_center(request):
    feed_form = RSSFeedSourceForm()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'sync_now':
            provider = request.POST.get('provider', 'all')
            log = sync_news(provider)
            if log.status == SyncLog.Status.FAILED:
                messages.error(request, f'Sync failed: {log.error_message}')
            else:
                messages.success(
                    request,
                    f'Sync complete ({log.provider}): {log.inserted_count} new stories added, '
                    f'{log.skipped_duplicates} duplicates skipped.',
                )
            return redirect('dashboard:sync_center')

        if action == 'recluster':
            total = cluster_all_published()
            messages.success(request, f'Re-clustered and scored {total} published stories.')
            return redirect('dashboard:sync_center')

        if action == 'add_feed':
            feed_form = RSSFeedSourceForm(request.POST)
            if feed_form.is_valid():
                feed_form.save()
                messages.success(request, 'RSS feed added.')
                return redirect('dashboard:sync_center')

        if action == 'toggle_feed':
            feed = get_object_or_404(RSSFeedSource, pk=_safe_int(request.POST.get('id')))
            feed.is_active = not feed.is_active
            feed.save(update_fields=['is_active'])
            messages.success(request, f'"{feed.name}" is now {"active" if feed.is_active else "paused"}.')
            return redirect('dashboard:sync_center')

        if action == 'delete_feed':
            feed = get_object_or_404(RSSFeedSource, pk=_safe_int(request.POST.get('id')))
            feed.delete()
            messages.success(request, 'RSS feed removed.')
            return redirect('dashboard:sync_center')

    provider_status = [
        {
            'key': 'rss',
            'label': 'RSS Feeds (feedparser)',
            'configured': PROVIDERS['rss'].is_configured(),
            'note': f"{RSSFeedSource.objects.filter(is_active=True).count()} active feeds (no API key needed)",
        },
        {
            'key': 'newsdata',
            'label': 'NewsData.io API',
            'configured': PROVIDERS['newsdata'].is_configured(),
            'note': 'Active via NEWSDATA_API_KEY' if bool(django_settings.NEWSDATA_API_KEY) else 'Add NEWSDATA_API_KEY in .env to enable',
        },
        {
            'key': 'gnews',
            'label': 'GNews.io API',
            'configured': PROVIDERS['gnews'].is_configured(),
            'note': 'Active via GNEWS_API_KEY' if bool(django_settings.GNEWS_API_KEY) else 'Add GNEWS_API_KEY in .env to enable',
        },
    ]

    return render(
        request,
        'dashboard/sync_center.html',
        {
            'provider_status': provider_status,
            'feeds': RSSFeedSource.objects.select_related('default_category').order_by('name'),
            'logs': SyncLog.objects.all()[:15],
            'feed_form': feed_form,
        },
    )


@staff_required
def settings_view(request):
    site_obj = SiteSettings.load()
    old_logo = site_obj.logo
    old_logo_url = site_obj.logo_url

    if request.method == 'POST':
        form = SiteSettingsForm(request.POST, request.FILES, instance=site_obj)
        if form.is_valid():
            saved = form.save(commit=False)
            if form.cleaned_data.get('remove_logo'):
                if old_logo:
                    old_logo.delete(save=False)
                saved.logo = None
                if saved.logo_url == old_logo_url:
                    saved.logo_url = ''
            elif 'logo' in request.FILES and old_logo and old_logo != saved.logo:
                old_logo.delete(save=False)
            saved.save()
            messages.success(request, 'Theme and site settings saved.')
            return redirect('dashboard:settings')
    else:
        form = SiteSettingsForm(instance=site_obj)

    return render(request, 'dashboard/settings.html', {'form': form, 'site_obj': site_obj})


@staff_required
def change_password_view(request):
    if request.method == 'POST':
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(request, 'Password updated successfully.')
            return redirect('dashboard:password')
    else:
        form = PasswordChangeForm(request.user)

    return render(request, 'dashboard/change_password.html', {'form': form})


@staff_required
def users_view(request):
    form = StaffCreateForm()
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create' and request.user.is_superuser:
            form = StaffCreateForm(request.POST)
            if form.is_valid():
                User.objects.create_user(
                    username=form.cleaned_data['username'],
                    email=form.cleaned_data['email'],
                    password=form.cleaned_data['password'],
                    is_staff=True,
                )
                messages.success(request, 'Editorial staff account created.')
                return redirect('dashboard:users')
        elif action == 'toggle_active' and request.user.is_superuser:
            target = get_object_or_404(User, pk=_safe_int(request.POST.get('id')))
            if target.pk == request.user.pk:
                messages.error(request, 'You cannot deactivate your own active session.')
            else:
                target.is_active = not target.is_active
                target.save(update_fields=['is_active'])
                messages.success(request, f'Account "{target.username}" updated.')
            return redirect('dashboard:users')

    staff_users = User.objects.filter(Q(is_staff=True) | Q(is_superuser=True)).order_by('-is_superuser', 'username')
    return render(request, 'dashboard/users.html', {'staff_users': staff_users, 'form': form})
