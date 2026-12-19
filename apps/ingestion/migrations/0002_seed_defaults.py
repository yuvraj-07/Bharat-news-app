from django.db import migrations
from django.utils.text import slugify


DEFAULT_CATEGORIES = [
    ('General', True),
    ('National', False),
    ('World', False),
    ('Business', False),
    ('Technology', False),
    ('Sports', False),
    ('Entertainment', False),
    ('Politics', False),
    ('Health', False),
    ('Education', False),
]

DEFAULT_RSS_FEEDS = [
    ('The Hindu — National', 'https://www.thehindu.com/news/national/feeder/default.rss', 'National'),
    ('NDTV — India', 'https://feeds.feedburner.com/ndtvnews-india-news', 'National'),
    ('Times of India — India', 'https://timesofindia.indiatimes.com/rssfeeds/-2128936835.cms', 'National'),
    ('Times of India — Business', 'https://timesofindia.indiatimes.com/rssfeeds/1898055.cms', 'Business'),
    ('Times of India — Sports', 'https://timesofindia.indiatimes.com/rssfeeds/4719148.cms', 'Sports'),
    ('Times of India — Entertainment', 'https://timesofindia.indiatimes.com/rssfeeds/1081479906.cms', 'Entertainment'),
    ('BBC News — World', 'https://feeds.bbci.co.uk/news/world/rss.xml', 'World'),
    ('BBC News — Technology', 'https://feeds.bbci.co.uk/news/technology/rss.xml', 'Technology'),
    ('BBC News — Health', 'https://feeds.bbci.co.uk/news/health/rss.xml', 'Health'),
]


def seed_defaults(apps, _schema_editor):
    SiteSettings = apps.get_model('core', 'SiteSettings')
    Category = apps.get_model('news', 'Category')
    RSSFeedSource = apps.get_model('ingestion', 'RSSFeedSource')

    SiteSettings.objects.get_or_create(
        pk=1,
        defaults={
            'site_name': 'Bharat News',
            'tagline': 'India • World • Business • Technology • Sports',
            'primary_color': '#e31e24',
            'secondary_color': '#111827',
            'meta_description': 'Latest breaking news and top stories across India and the world.',
            'footer_text': 'Independent digital news platform delivering timely stories across India and the world.',
        },
    )

    cat_map = {}
    for name, is_protected in DEFAULT_CATEGORIES:
        cat, _ = Category.objects.get_or_create(
            name=name,
            defaults={'slug': slugify(name), 'is_protected': is_protected},
        )
        cat_map[name] = cat

    for name, feed_url, cat_name in DEFAULT_RSS_FEEDS:
        RSSFeedSource.objects.get_or_create(
            feed_url=feed_url,
            defaults={
                'name': name,
                'default_category': cat_map.get(cat_name, cat_map['General']),
                'is_active': True,
            },
        )


def reverse_noop(_apps, _schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0001_initial'),
        ('news', '0001_initial'),
        ('ingestion', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_defaults, reverse_noop),
    ]
