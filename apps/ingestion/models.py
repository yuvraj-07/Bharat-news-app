from django.db import models

from apps.news.models import Category


class RSSFeedSource(models.Model):
    """Configurable RSS/Atom feed synced automatically on schedule."""

    name = models.CharField(max_length=120)
    feed_url = models.URLField(max_length=500, unique=True)
    default_category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='rss_feeds',
    )
    is_active = models.BooleanField(default=True)
    etag = models.CharField(max_length=255, blank=True)
    last_modified_header = models.CharField(max_length=255, blank=True)
    last_fetched_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'RSS Feed Source'
        verbose_name_plural = 'RSS Feed Sources'

    def __str__(self) -> str:
        return self.name


class SyncLog(models.Model):
    """Audit log recording each automated or manual news sync execution."""

    class Status(models.TextChoices):
        SUCCESS = 'success', 'Success'
        PARTIAL = 'partial', 'Partial'
        FAILED = 'failed', 'Failed'

    provider = models.CharField(max_length=50, default='all')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUCCESS)
    fetched_count = models.PositiveIntegerField(default=0)
    inserted_count = models.PositiveIntegerField(default=0)
    skipped_duplicates = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True)
    ran_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-ran_at']
        verbose_name = 'Sync Log'
        verbose_name_plural = 'Sync Logs'

    def __str__(self) -> str:
        return f'{self.provider} ({self.status}) — +{self.inserted_count} @ {self.ran_at:%Y-%m-%d %H:%M}'
