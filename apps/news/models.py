import math
import time

from django.conf import settings
from django.db import models
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.text import slugify

from apps.core.utils import (
    extract_youtube_embed,
    html_to_plain_excerpt,
    sanitize_rich_html,
)


def _generate_unique_slug(model_cls, title: str, instance_pk=None, max_len: int = 260) -> str:
    base = slugify(title)[:max_len].strip('-') or f'item-{int(time.time())}'
    candidate = base
    counter = 2
    qs = model_cls.objects.all()
    if instance_pk is not None:
        qs = qs.exclude(pk=instance_pk)
    while qs.filter(slug=candidate).exists():
        suffix = f'-{counter}'
        candidate = f'{base[: max_len - len(suffix)]}{suffix}'
        counter += 1
    return candidate


class Category(models.Model):
    """Editorial news category with slugged URL and protected fallback support."""

    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    is_protected = models.BooleanField(
        default=False,
        help_text='Protected fallback categories (e.g. General) cannot be deleted.',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Categories'

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _generate_unique_slug(Category, self.name, self.pk, max_len=110)
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse('news:category', kwargs={'slug': self.slug})

    @classmethod
    def get_default_general(cls) -> 'Category':
        obj, _ = cls.objects.get_or_create(
            name='General',
            defaults={'slug': 'general', 'is_protected': True},
        )
        return obj


class StoryCluster(models.Model):
    """
    Groups articles across multiple outlets covering the same news event
    for multi-source comparison and future AI corroboration checks.
    """

    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=280, unique=True, blank=True)
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='clusters',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        verbose_name = 'Story Cluster'
        verbose_name_plural = 'Story Clusters'

    def __str__(self) -> str:
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = _generate_unique_slug(StoryCluster, self.title, self.pk, max_len=260)
        super().save(*args, **kwargs)


class ArticleQuerySet(models.QuerySet):
    def published(self):
        return (
            self.filter(status=Article.Status.PUBLISHED)
            .select_related('category', 'author', 'cluster')
            .order_by('-published_at', '-id')
        )

    def with_source_counts(self):
        return self.annotate(
            source_coverage_count=Count(
                'cluster__articles__source_name',
                filter=Q(cluster__articles__status=Article.Status.PUBLISHED),
                distinct=True,
            )
        )

    def search(self, query: str):
        term = (query or '').strip()
        if not term:
            return self
        return self.filter(
            Q(title__icontains=term)
            | Q(title_hi__icontains=term)
            | Q(excerpt__icontains=term)
            | Q(brief_summary__icontains=term)
            | Q(brief_summary_hi__icontains=term)
            | Q(content__icontains=term)
            | Q(source_name__icontains=term)
        )


class Article(models.Model):
    """News story created either manually by admins or synced from APIs/RSS."""

    class Status(models.TextChoices):
        DRAFT = 'draft', 'Draft'
        PUBLISHED = 'published', 'Published'
        HIDDEN = 'hidden', 'Hidden'

    class SourceType(models.TextChoices):
        MANUAL = 'manual', 'Manual Editorial'
        API = 'api', 'News API'
        RSS = 'rss', 'RSS Feed'

    class VerificationStatus(models.TextChoices):
        UNVERIFIED = 'unverified', 'Single Source / Unchecked'
        MULTI_SOURCE = 'multi_source', 'Multi-Source Corroborated'
        VERIFIED_TRUE = 'verified_true', 'Verified True'
        DISPUTED = 'disputed', 'Disputed / Missing Context'
        MISLEADING = 'misleading', 'Misleading / Fake Alert'

    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=280, unique=True, blank=True)
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name='articles',
    )
    cluster = models.ForeignKey(
        StoryCluster,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='articles',
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='articles',
    )
    excerpt = models.TextField(blank=True)
    brief_summary = models.CharField(
        max_length=420,
        blank=True,
        help_text='Concise ~60-word digest shown in 60-Second Briefs mode.',
    )
    content = models.TextField()
    title_hi = models.CharField(max_length=400, blank=True)
    excerpt_hi = models.TextField(blank=True)
    brief_summary_hi = models.CharField(max_length=600, blank=True)
    content_hi = models.TextField(blank=True)
    hindi_translated_at = models.DateTimeField(null=True, blank=True)
    image = models.ImageField(upload_to='articles/', blank=True, null=True)
    external_image_url = models.URLField(max_length=1000, blank=True)
    youtube_url = models.URLField(max_length=500, blank=True)
    source_type = models.CharField(
        max_length=20,
        choices=SourceType.choices,
        default=SourceType.MANUAL,
        db_index=True,
    )
    source_name = models.CharField(max_length=120, default='Bharat News Desk')
    source_url = models.URLField(max_length=1000, blank=True, null=True, unique=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    is_featured = models.BooleanField(default=False, db_index=True)
    is_breaking = models.BooleanField(default=False, db_index=True)
    views_count = models.PositiveIntegerField(default=0)
    verification_status = models.CharField(
        max_length=25,
        choices=VerificationStatus.choices,
        default=VerificationStatus.UNVERIFIED,
        db_index=True,
    )
    credibility_score = models.PositiveSmallIntegerField(default=62)
    fact_check_notes = models.TextField(blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ArticleQuerySet.as_manager()

    class Meta:
        ordering = ['-published_at', '-id']
        indexes = [
            models.Index(fields=['status', '-published_at']),
            models.Index(fields=['category', 'status']),
            models.Index(fields=['verification_status', '-published_at']),
        ]

    def __str__(self) -> str:
        return self.title

    def regenerate_slug(self) -> None:
        self.slug = _generate_unique_slug(Article, self.title, self.pk, max_len=260)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.regenerate_slug()

        self.content = sanitize_rich_html(self.content)
        if (self.content_hi or '').strip():
            self.content_hi = sanitize_rich_html(self.content_hi)
        if not (self.excerpt or '').strip() and self.content:
            self.excerpt = html_to_plain_excerpt(self.content, max_length=220)
        if not (self.brief_summary or '').strip():
            self.brief_summary = html_to_plain_excerpt(self.content or self.excerpt, max_length=360)

        if self.status == self.Status.PUBLISHED and self.published_at is None:
            self.published_at = timezone.now()

        if self.source_url == '':
            self.source_url = None

        self.credibility_score = max(0, min(100, int(self.credibility_score or 0)))

        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse('news:article_detail', kwargs={'slug': self.slug})

    @property
    def display_image_url(self) -> str:
        if self.image:
            return self.image.url
        return self.external_image_url or ''

    @property
    def responsive_image_srcset(self) -> str:
        """Return CDN responsive image variants for external sources with verified alternates."""
        if self.image or not self.external_image_url:
            return ''
        url = self.external_image_url
        if '//th-i.thgim.com/' in url and '/alternates/LANDSCAPE_1200/' in url:
            u320 = url.replace('/alternates/LANDSCAPE_1200/', '/alternates/LANDSCAPE_320/')
            u615 = url.replace('/alternates/LANDSCAPE_1200/', '/alternates/LANDSCAPE_615/')
            return f'{u320} 320w, {u615} 615w, {url} 1200w'
        return ''

    @property
    def youtube_embed_url(self) -> str:
        return extract_youtube_embed(self.youtube_url)

    @property
    def reading_time_minutes(self) -> int:
        words = len(strip_tags(self.content or '').split())
        return max(1, math.ceil(words / 200))

    @property
    def is_external_source(self) -> bool:
        return self.source_type != self.SourceType.MANUAL

    @property
    def cluster_sources_count(self) -> int:
        if not self.cluster_id:
            return 1
        return (
            self.cluster.articles.filter(status=self.Status.PUBLISHED)
            .values('source_name')
            .distinct()
            .count()
            or 1
        )

    @property
    def verification_badge_tone(self) -> str:
        mapping = {
            self.VerificationStatus.VERIFIED_TRUE: 'verified',
            self.VerificationStatus.MULTI_SOURCE: 'multi',
            self.VerificationStatus.DISPUTED: 'disputed',
            self.VerificationStatus.MISLEADING: 'misleading',
            self.VerificationStatus.UNVERIFIED: 'single',
        }
        return mapping.get(self.verification_status, 'single')

    @property
    def audio_script_text(self) -> str:
        cached = getattr(self, '_display_audio_script', None)
        if cached:
            return cached
        plain = html_to_plain_excerpt(self.content, max_length=3500)
        return f'{self.title}. Reported by {self.source_name}. {plain}'

    @property
    def display_title(self) -> str:
        return getattr(self, '_display_title', None) or self.title

    @property
    def display_excerpt(self) -> str:
        val = getattr(self, '_display_excerpt', None)
        return val if val is not None else self.excerpt

    @property
    def display_brief_summary(self) -> str:
        val = getattr(self, '_display_brief_summary', None)
        return val if val is not None else self.brief_summary

    @property
    def display_content(self) -> str:
        val = getattr(self, '_display_content', None)
        return val if val is not None else self.content

    @property
    def display_category_name(self) -> str:
        return getattr(self, '_display_category_name', None) or self.category.name

    @property
    def display_lang(self) -> str:
        return getattr(self, '_display_lang', None) or 'en'
