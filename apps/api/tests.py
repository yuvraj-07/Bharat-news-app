from django.test import TestCase
from django.urls import reverse

from apps.news.models import Article, Category
from apps.news.services import cluster_and_score_article


class ApiTests(TestCase):
    def setUp(self):
        self.nat = Category.objects.get(name='National')
        self.pub = Article.objects.create(
            title='Union Budget Highlights',
            category=self.nat,
            content='<p>Key takeaways for citizens.</p>',
            status=Article.Status.PUBLISHED,
            is_breaking=True,
        )
        self.draft = Article.objects.create(
            title='Hidden Draft Story',
            category=self.nat,
            content='<p>Not live yet.</p>',
            status=Article.Status.DRAFT,
        )

    def test_api_news_list_and_detail_never_expose_drafts(self):
        list_res = self.client.get(reverse('api:news_list'))
        self.assertEqual(list_res.status_code, 200)
        payload = list_res.json()
        self.assertTrue(payload['success'])
        self.assertEqual(payload['pagination']['total'], 1)
        self.assertEqual(payload['data'][0]['slug'], self.pub.slug)
        self.assertNotIn('content', payload['data'][0])
        self.assertNotIn('content_html', payload['data'][0])

        detail_ok = self.client.get(reverse('api:news_detail', kwargs={'lookup': self.pub.slug}))
        self.assertEqual(detail_ok.status_code, 200)
        self.assertEqual(detail_ok.json()['data']['title'], 'Union Budget Highlights')
        self.assertIn('content', detail_ok.json()['data'])
        self.assertIn('content_html', detail_ok.json()['data'])

        detail_draft = self.client.get(reverse('api:news_detail', kwargs={'lookup': self.draft.slug}))
        self.assertEqual(detail_draft.status_code, 404)

    def test_categories_settings_and_openapi_schema(self):
        cats = self.client.get(reverse('api:categories'))
        self.assertEqual(cats.status_code, 200)
        self.assertEqual(len(cats.json()['data']), 1)

        settings_res = self.client.get(reverse('api:settings'))
        self.assertEqual(settings_res.status_code, 200)
        self.assertEqual(settings_res.json()['data']['site_name'], 'Bharat News')

        schema_res = self.client.get(reverse('api:schema'))
        self.assertEqual(schema_res.status_code, 200)

    def test_api_includes_trust_fields_and_related_coverage(self):
        sibling = Article.objects.create(
            title='Union Budget Highlights Explained for Taxpayers',
            category=self.nat,
            content='<p>Second outlet breakdown.</p>',
            source_type=Article.SourceType.RSS,
            source_name='The Hindu',
            source_url='https://example.com/budget-hindu',
            status=Article.Status.PUBLISHED,
        )
        cluster_and_score_article(self.pub)
        cluster_and_score_article(sibling)

        detail = self.client.get(reverse('api:news_detail', kwargs={'lookup': self.pub.slug}))
        self.assertEqual(detail.status_code, 200)
        data = detail.json()['data']
        self.assertEqual(data['sources_count'], 2)
        self.assertEqual(len(data['related_coverage']), 1)
        self.assertEqual(data['verification_status'], Article.VerificationStatus.MULTI_SOURCE)

        verified_list = self.client.get(reverse('api:news_list') + '?verified=1')
        self.assertEqual(verified_list.status_code, 200)
        self.assertEqual(verified_list.json()['pagination']['total'], 2)

    def test_unicode_digit_lookup_returns_404_instead_of_500(self):
        for bad_lookup in ('²', '١٢٣'):
            res = self.client.get(reverse('api:news_detail', kwargs={'lookup': bad_lookup}))
            self.assertEqual(res.status_code, 404)
