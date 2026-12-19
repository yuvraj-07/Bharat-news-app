from django.contrib import admin

from apps.ingestion.models import RSSFeedSource, SyncLog


@admin.register(RSSFeedSource)
class RSSFeedSourceAdmin(admin.ModelAdmin):
    list_display = ('name', 'default_category', 'is_active', 'last_fetched_at')
    list_filter = ('is_active', 'default_category')
    search_fields = ('name', 'feed_url')


@admin.register(SyncLog)
class SyncLogAdmin(admin.ModelAdmin):
    list_display = ('provider', 'status', 'fetched_count', 'inserted_count', 'skipped_duplicates', 'ran_at')
    list_filter = ('provider', 'status')
    readonly_fields = ('provider', 'status', 'fetched_count', 'inserted_count', 'skipped_duplicates', 'error_message', 'ran_at')
