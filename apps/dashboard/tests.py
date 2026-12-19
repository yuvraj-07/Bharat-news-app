from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.news.models import Article, Category, StoryCluster
from apps.news.services import cluster_and_score_article

User = get_user_model()


class ControlRoomTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_superuser(
            username='admin_test',
            email='admin@example.com',
            password='StrongPassword!123',
        )

    def test_unauthenticated_redirects_to_login(self):
        res = self.client.get(reverse('dashboard:index'))
        self.assertRedirects(res, reverse('dashboard:login'))

    def test_login_rate_limiting_blocks_after_five_failures(self):
        url = reverse('dashboard:login')
        for _ in range(5):
            self.client.post(url, {'username': 'admin_test', 'password': 'wrong'})
        res = self.client.post(url, {'username': 'admin_test', 'password': 'StrongPassword!123'})
        self.assertContains(res, 'Too many failed sign-in attempts')

    def test_category_delete_protects_general_and_reassigns_others(self):
        self.client.force_login(self.admin)
        general = Category.objects.get(name='General')
        sports = Category.objects.get(name='Sports')
        article = Article.objects.create(
            title='Cricket Final',
            category=sports,
            content='<p>Match report</p>',
            status=Article.Status.PUBLISHED,
        )

        # Cannot delete General
        self.client.post(reverse('dashboard:categories'), {'action': 'delete', 'id': general.id})
        self.assertTrue(Category.objects.filter(pk=general.pk).exists())

        # Deleting Sports moves article to General
        self.client.post(reverse('dashboard:categories'), {'action': 'delete', 'id': sports.id})
        self.assertFalse(Category.objects.filter(pk=sports.pk).exists())
        article.refresh_from_db()
        self.assertEqual(article.category, general)

    def test_article_delete_requires_post(self):
        self.client.force_login(self.admin)
        cat = Category.objects.get(name='National')
        article = Article.objects.create(
            title='Delete Me',
            category=cat,
            content='<p>Test</p>',
        )
        url = reverse('dashboard:news_delete', kwargs={'pk': article.pk})
        self.assertEqual(self.client.get(url).status_code, 405)
        res = self.client.post(url, {'next': 'https://evil.example/phish'})
        self.assertRedirects(res, reverse('dashboard:news_list'))
        self.assertFalse(Article.objects.filter(pk=article.pk).exists())

    def test_spoofed_forwarded_for_cannot_bypass_username_lockout(self):
        url = reverse('dashboard:login')
        for i in range(5):
            self.client.post(
                url,
                {'username': 'admin_test', 'password': 'wrong'},
                HTTP_X_FORWARDED_FOR=f'10.0.0.{i + 1}',
            )
        res = self.client.post(
            url,
            {'username': 'admin_test', 'password': 'StrongPassword!123'},
            HTTP_X_FORWARDED_FOR='10.0.0.99',
        )
        self.assertContains(res, 'Too many failed sign-in attempts')

    def test_hiding_article_dissolves_two_article_cluster_and_updates_sibling(self):
        self.client.force_login(self.admin)
        nat = Category.objects.get(name='National')
        a1 = Article.objects.create(
            title='RBI holds repo rate steady after policy review',
            category=nat,
            content='<p>Source one.</p>',
            source_type=Article.SourceType.RSS,
            source_name='The Hindu',
            source_url='https://example.com/rbi-1',
            status=Article.Status.PUBLISHED,
        )
        a2 = Article.objects.create(
            title='Policy review keeps RBI repo rate steady at 6.5 percent',
            category=nat,
            content='<p>Source two.</p>',
            source_type=Article.SourceType.RSS,
            source_name='NDTV',
            source_url='https://example.com/rbi-2',
            status=Article.Status.PUBLISHED,
        )
        cluster_and_score_article(a1)
        cluster_and_score_article(a2)
        a1.refresh_from_db()
        self.assertEqual(a1.verification_status, Article.VerificationStatus.MULTI_SOURCE)

        self.client.post(
            reverse('dashboard:news_toggle_status', kwargs={'pk': a2.pk}),
            {'status': 'hidden'},
        )
        a1.refresh_from_db()
        self.assertIsNone(a1.cluster_id)
        self.assertEqual(a1.verification_status, Article.VerificationStatus.UNVERIFIED)
        self.assertEqual(StoryCluster.objects.count(), 0)

    def test_invalid_post_id_returns_404_and_sync_errors_render(self):
        self.client.force_login(self.admin)
        cat_res = self.client.post(reverse('dashboard:categories'), {'action': 'edit', 'id': 'abc', 'name': 'X'})
        self.assertEqual(cat_res.status_code, 404)

        sync_res = self.client.post(
            reverse('dashboard:sync_center'),
            {'action': 'add_feed', 'name': 'Bad Feed', 'feed_url': 'not-a-valid-url'},
        )
        self.assertEqual(sync_res.status_code, 200)
        self.assertContains(sync_res, 'alert-error')

    def test_editor_sanitizes_failed_post_and_rematches_cluster_and_refreshes_summary(self):
        self.client.force_login(self.admin)
        nat = Category.objects.get(name='National')
        other = Article.objects.create(
            title='Metro phase four extension approved for east corridor',
            category=nat,
            content='<p>Other source metro report.</p>',
            source_type=Article.SourceType.RSS,
            source_name='The Hindu',
            source_url='https://example.com/metro-1',
            status=Article.Status.PUBLISHED,
        )
        mine = Article.objects.create(
            title='East corridor metro phase four extension gets approval',
            category=nat,
            content='<p>Initial draft body about metro.</p>',
            status=Article.Status.PUBLISHED,
        )
        cluster_and_score_article(other)
        cluster_and_score_article(mine)
        mine.refresh_from_db()
        self.assertIsNotNone(mine.cluster_id)

        # Invalid YouTube URL triggers validation error, but <script> must be stripped in re-render
        edit_url = reverse('dashboard:news_edit', kwargs={'pk': mine.pk})
        bad_res = self.client.post(
            edit_url,
            {
                'title': mine.title,
                'category': nat.id,
                'status': 'published',
                'excerpt': mine.excerpt,
                'brief_summary': mine.brief_summary,
                'content': '<p>Safe text</p><script>alert(1)</script>',
                'youtube_url': 'https://evil.example/not-youtube',
                'verification_status': mine.verification_status,
                'credibility_score': mine.credibility_score,
            },
        )
        self.assertEqual(bad_res.status_code, 200)
        self.assertNotContains(bad_res, '<script>alert(1)</script>')

        # Changing headline & content detaches from old cluster and refreshes auto-summary
        ok_res = self.client.post(
            edit_url,
            {
                'title': 'Completely unrelated agriculture subsidy announcement',
                'category': nat.id,
                'status': 'published',
                'excerpt': mine.excerpt,
                'brief_summary': mine.brief_summary,
                'content': '<p>Updated comprehensive report on national farming subsidies and MSP.</p>',
                'verification_status': mine.verification_status,
                'credibility_score': mine.credibility_score,
            },
        )
        self.assertEqual(ok_res.status_code, 302)
        mine.refresh_from_db()
        self.assertIsNone(mine.cluster_id)
        self.assertEqual(StoryCluster.objects.count(), 0)
        self.assertIn('farming subsidies', mine.brief_summary)

    def test_editing_english_article_clears_stale_hindi_cache(self):
        self.client.force_login(self.admin)
        nat = Category.objects.get(name='National')
        art = Article.objects.create(
            title='Original English headline',
            title_hi='पुराना हिंदी शीर्षक',
            content='<p>Original English body.</p>',
            content_hi='<p>पुराना हिंदी विवरण।</p>',
            category=nat,
            status=Article.Status.PUBLISHED,
        )
        edit_url = reverse('dashboard:news_edit', kwargs={'pk': art.pk})
        res = self.client.post(
            edit_url,
            {
                'title': 'Updated English headline today',
                'category': nat.id,
                'status': 'published',
                'excerpt': '',
                'brief_summary': '',
                'content': '<p>Completely rewritten English report today.</p>',
                'title_hi': art.title_hi,
                'brief_summary_hi': '',
                'content_hi': art.content_hi,
                'verification_status': art.verification_status,
                'credibility_score': art.credibility_score,
            },
        )
        self.assertRedirects(res, reverse('dashboard:news_list'))
        art.refresh_from_db()
        self.assertEqual(art.title_hi, '')
        self.assertEqual(art.content_hi, '')
