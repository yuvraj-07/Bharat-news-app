from django.contrib.sitemaps import Sitemap

from apps.news.models import Article, Category


class ArticleSitemap(Sitemap):
    changefreq = 'hourly'
    priority = 0.8

    def items(self):
        return Article.objects.published()

    def lastmod(self, obj):
        return obj.updated_at


class CategorySitemap(Sitemap):
    changefreq = 'daily'
    priority = 0.6

    def items(self):
        return Category.objects.filter(articles__status=Article.Status.PUBLISHED).distinct()
