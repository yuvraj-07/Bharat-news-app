from django.contrib.syndication.views import Feed
from django.utils.html import strip_tags

from apps.core.models import SiteSettings
from apps.news.models import Article


class LatestNewsRssFeed(Feed):
    link = '/'

    def title(self):
        return f'{SiteSettings.load().site_name} — Latest News'

    def description(self):
        return SiteSettings.load().meta_description

    def items(self):
        return Article.objects.published()[:25]

    def item_title(self, item):
        return item.title

    def item_description(self, item):
        return item.excerpt or strip_tags(item.content)[:220]

    def item_pubdate(self, item):
        return item.published_at
