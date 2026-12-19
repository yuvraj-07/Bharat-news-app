from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.ingestion.models import RSSFeedSource, SyncLog
from apps.ingestion.services import sync_news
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
