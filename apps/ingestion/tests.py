from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.ingestion.models import RSSFeedSource, SyncLog
from apps.ingestion.services import SYNC_LOCK_KEY, maybe_trigger_background_sync, sync_news
from apps.news.models import Article

SAMPLE_RSS_XML = b"""<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">
  <channel>
    <title>India Today Sample</title>
    <item>
      <title>ISRO Announces Next Mission - Space Desk</title>
      <link>https://example.com/isro-mission-1</link>
      <description>&lt;p&gt;India space agency unveiled new mission timeline.&lt;/p&gt;</description>
      <pubDate>Thu, 17 Dec 2026 08:00:00 GMT</pubDate>
      <media:thumbnail url="https://example.com/thumb.jpg" />
    </item>
  </channel>
</rss>
"""


class IngestionPipelineTests(TestCase):
    def setUp(self):
        RSSFeedSource.objects.exclude(feed_url='https://example.com/rss').delete()
        RSSFeedSource.objects.create(
            name='Test Feed',
            feed_url='https://example.com/rss',
            is_active=True,
        )

    @patch('apps.ingestion.providers.requests.get')
    def test_sync_news_auto_publishes_and_deduplicates(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.content = SAMPLE_RSS_XML
        mock_resp.raise_for_status.return_value = None
        mock_get.return_value = mock_resp

        log1 = sync_news('rss')
        self.assertEqual(log1.status, SyncLog.Status.SUCCESS)
        self.assertEqual(log1.inserted_count, 1)
        self.assertEqual(Article.objects.filter(status=Article.Status.PUBLISHED).count(), 1)

        article = Article.objects.get(source_url='https://example.com/isro-mission-1')
        self.assertEqual(article.external_image_url, 'https://example.com/thumb.jpg')

        # Second sync with same story must skip duplicate
        log2 = sync_news('rss')
        self.assertEqual(log2.inserted_count, 0)
        self.assertEqual(log2.skipped_duplicates, 1)
        self.assertEqual(Article.objects.count(), 1)

    @patch('apps.ingestion.providers.requests.get')
    def test_identical_syndicated_headline_from_different_outlets_is_kept(self, mock_get):
        RSSFeedSource.objects.create(
            name='Second Outlet',
            feed_url='https://example.com/rss2',
            is_active=True,
        )
        xml_second = SAMPLE_RSS_XML.replace(b'https://example.com/isro-mission-1', b'https://other.example.com/isro-mission-1')

        resp1 = MagicMock()
        resp1.content = SAMPLE_RSS_XML
        resp1.raise_for_status.return_value = None

        resp2 = MagicMock()
        resp2.content = xml_second
        resp2.raise_for_status.return_value = None

        mock_get.side_effect = [resp2, resp1]
        log = sync_news('rss')
        self.assertEqual(log.inserted_count, 2)
        articles = list(Article.objects.all())
        self.assertEqual(articles[0].cluster_id, articles[1].cluster_id)
        self.assertEqual(articles[0].verification_status, Article.VerificationStatus.MULTI_SOURCE)

    @override_settings(SYNC_SECRET='top-secret-sync-token')
    def test_internal_sync_endpoint_enforces_secret_header(self):
        url = reverse('ingestion:internal_sync')
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(
            self.client.post(url, HTTP_X_SYNC_SECRET='wrong').status_code,
            403,
        )
        with patch('apps.ingestion.providers.requests.get') as mock_get:
            mock_resp = MagicMock()
            mock_resp.content = SAMPLE_RSS_XML
            mock_resp.raise_for_status.return_value = None
            mock_get.return_value = mock_resp

            res = self.client.post(url, HTTP_X_SYNC_SECRET='top-secret-sync-token')
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json()['success'])

    @patch('apps.ingestion.providers.requests.get')
    def test_rss_conditional_etag_and_304_not_modified(self, mock_get):
        resp_200 = MagicMock()
        resp_200.status_code = 200
        resp_200.content = SAMPLE_RSS_XML
        resp_200.headers = {'ETag': '"v1-rss"', 'Last-Modified': 'Fri, 18 Dec 2026 10:00:00 GMT'}
        resp_200.raise_for_status.return_value = None

        resp_304 = MagicMock()
        resp_304.status_code = 304

        mock_get.side_effect = [resp_200, resp_304]

        log1 = sync_news('rss')
        self.assertEqual(log1.inserted_count, 1)
        feed = RSSFeedSource.objects.get(feed_url='https://example.com/rss')
        self.assertEqual(feed.etag, '"v1-rss"')
        self.assertEqual(feed.last_modified_header, 'Fri, 18 Dec 2026 10:00:00 GMT')

        log2 = sync_news('rss')
        self.assertEqual(log2.inserted_count, 0)
        self.assertEqual(log2.fetched_count, 0)
        sent_headers = mock_get.call_args_list[1].kwargs['headers']
        self.assertEqual(sent_headers['If-None-Match'], '"v1-rss"')
        self.assertEqual(sent_headers['If-Modified-Since'], 'Fri, 18 Dec 2026 10:00:00 GMT')

    @override_settings(TESTING=False, AUTO_SYNC_ON_REQUEST=True, AUTO_SYNC_INTERVAL_SECONDS=300)
    def test_maybe_trigger_background_sync_respects_interval_and_lock(self):
        cache.clear()
        fresh_log = SyncLog.objects.create(provider='rss', status=SyncLog.Status.SUCCESS)
        self.assertFalse(maybe_trigger_background_sync())

        stale_time = timezone.now() - timedelta(minutes=15)
        SyncLog.objects.filter(pk=fresh_log.pk).update(ran_at=stale_time)
        cache.delete('bn_last_sync_ts')

        cache.set(SYNC_LOCK_KEY, '1', timeout=60)
        self.assertFalse(maybe_trigger_background_sync())
        cache.delete(SYNC_LOCK_KEY)

        with patch('apps.ingestion.services.threading.Thread') as mock_thread:
            self.assertTrue(maybe_trigger_background_sync())
            mock_thread.assert_called_once()
            self.assertFalse(maybe_trigger_background_sync())
            cache.delete(SYNC_LOCK_KEY)

    @override_settings(
        SYNC_SECRET='sync-secret-123',
        CRON_SECRET='cron-bearer-456',
        ALLOW_BACKGROUND_THREADS=False,
        AUTO_TRANSLATE_ON_VIEW=True,
    )
    def test_internal_sync_supports_bearer_cron_secret_and_inline_translation(self):
        url = reverse('ingestion:internal_sync')
        with (
            patch('apps.ingestion.providers.requests.get') as mock_rss,
            patch('apps.core.translator.requests.Session.get') as mock_hi,
        ):
            mock_resp = MagicMock()
            mock_resp.content = SAMPLE_RSS_XML
            mock_resp.raise_for_status.return_value = None
            mock_rss.return_value = mock_resp

            def fake_hi(*_args, **kwargs):
                q = (kwargs.get('params') or {}).get('q', '')
                tr = '\n<901>\n'.join('हिंदी परीक्षण' for _ in q.split('\n<901>\n'))
                r = MagicMock()
                r.raise_for_status.return_value = None
                r.json.return_value = [[[tr, q, None, None]]]
                return r

            mock_hi.side_effect = fake_hi

            res = self.client.post(url, HTTP_AUTHORIZATION='Bearer cron-bearer-456')
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json()['success'])
            created = Article.objects.get(source_url='https://example.com/isro-mission-1')
            self.assertEqual(created.title_hi, 'हिंदी परीक्षण')
