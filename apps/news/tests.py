import gzip
from io import BytesIO
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image
import tempfile

from apps.core.utils import (
    extract_youtube_embed,
    optimize_uploaded_image,
    sanitize_rich_html,
    validate_hex_color,
)
from apps.news.models import Article, Category, StoryCluster
from apps.news.services import cluster_all_published, cluster_and_score_article

User = get_user_model()


class CoreAndArticleModelTests(TestCase):
    def test_youtube_embed_supports_all_url_shapes(self):
        self.assertEqual(
            extract_youtube_embed('https://youtu.be/dQw4w9WgXcQ'),
            'https://www.youtube.com/embed/dQw4w9WgXcQ',
        )
        self.assertEqual(
            extract_youtube_embed('https://www.youtube.com/watch?si=abc123&v=dQw4w9WgXcQ'),
            'https://www.youtube.com/embed/dQw4w9WgXcQ',
        )
        self.assertEqual(
            extract_youtube_embed('https://www.youtube.com/shorts/dQw4w9WgXcQ'),
            'https://www.youtube.com/embed/dQw4w9WgXcQ',
        )
        self.assertEqual(
            extract_youtube_embed('https://www.youtube.com/live/dQw4w9WgXcQ?feature=share'),
            'https://www.youtube.com/embed/dQw4w9WgXcQ',
        )
        self.assertEqual(extract_youtube_embed('https://example.com/not-youtube'), '')

    def test_sanitize_rich_html_removes_scripts_and_preserves_formatting(self):
        dirty = '<p>Hello <strong>India</strong></p><script>alert(1)</script><a href="https://example.com">Link</a>'
        cleaned = sanitize_rich_html(dirty)
        self.assertNotIn('<script>', cleaned)
        self.assertIn('<strong>India</strong>', cleaned)
        self.assertIn('href="https://example.com"', cleaned)

    def test_hex_color_validation(self):
        self.assertEqual(validate_hex_color('#E31E24'), '#e31e24')
        with self.assertRaises(ValidationError):
            validate_hex_color('red; background:url(x)')

    def test_optimize_uploaded_image_converts_to_webp(self):
        buf = BytesIO()
        Image.new('RGB', (1600, 900), color='crimson').save(buf, format='JPEG')
        upload = SimpleUploadedFile('photo.jpg', buf.getvalue(), content_type='image/jpeg')
        optimized = optimize_uploaded_image(upload)
        self.assertTrue(optimized.name.endswith('.webp'))

    def test_slug_stays_immutable_when_title_edited(self):
        cat = Category.objects.get(name='National')
        article = Article.objects.create(
            title='Original Headline',
            category=cat,
            content='<p>Story content here.</p>',
            status=Article.Status.PUBLISHED,
        )
        original_slug = article.slug
        article.title = 'Updated Headline With Fix'
        article.save()
        article.refresh_from_db()
        self.assertEqual(article.slug, original_slug)

    def test_responsive_image_srcset_variants(self):
        cat = Category.objects.get(name='National')
        hindu = Article(
            title='Hindu Story',
            category=cat,
            external_image_url='https://th-i.thgim.com/public/news/demo/alternates/LANDSCAPE_1200/pic.jpg',
        )
        self.assertIn('/alternates/LANDSCAPE_320/pic.jpg 320w', hindu.responsive_image_srcset)
        self.assertIn('/alternates/LANDSCAPE_615/pic.jpg 615w', hindu.responsive_image_srcset)
        self.assertIn('/alternates/LANDSCAPE_1200/pic.jpg 1200w', hindu.responsive_image_srcset)
        generic = Article(title='Generic Story', category=cat, external_image_url='https://example.com/pic.jpg')
        self.assertEqual(generic.responsive_image_srcset, '')


class PublicNewsViewTests(TestCase):
    def setUp(self):
        self.nat = Category.objects.get(name='National')
        self.sports = Category.objects.get(name='Sports')
        self.published = [
            Article.objects.create(
                title=f'Published Story {i}',
                category=self.nat if i % 2 == 0 else self.sports,
                content=f'<p>Detailed story body number {i}.</p>',
                status=Article.Status.PUBLISHED,
            )
            for i in range(1, 13)
        ]
        self.draft = Article.objects.create(
            title='Secret Draft Story',
            category=self.nat,
            content='<p>Unpublished draft body.</p>',
            status=Article.Status.DRAFT,
        )

    def test_homepage_excludes_drafts_and_shows_hero_only_on_page_one(self):
        res1 = self.client.get(reverse('news:home'))
        self.assertEqual(res1.status_code, 200)
        self.assertNotContains(res1, 'Secret Draft Story')
        self.assertContains(res1, 'id="top-stories"')

        res2 = self.client.get(reverse('news:home') + '?page=2')
        self.assertEqual(res2.status_code, 200)
        self.assertNotContains(res2, 'id="top-stories"')

    def test_draft_article_returns_404_publicly_and_200_for_staff_preview(self):
        url = self.draft.get_absolute_url()
        self.assertEqual(self.client.get(url).status_code, 404)

        staff = User.objects.create_user(username='editor', password='Password123!', is_staff=True)
        self.client.force_login(staff)
        res = self.client.get(url + '?preview=1')
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Draft Preview Mode')

    def test_header_drawer_icon_theme_toggle_and_accessible_footer_render(self):
        res = self.client.get(reverse('news:home'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'id="mobileDrawer"')
        self.assertContains(res, 'id="mobileSearchBtn"')
        self.assertContains(res, 'data-theme-toggle')
        self.assertContains(res, 'theme-icon-sun')
        self.assertContains(res, 'theme-icon-moon')
        self.assertNotContains(res, '>Dark Mode<')
        self.assertContains(res, 'aria-label="News sections"')
        self.assertContains(res, 'aria-label="Back to top"')
        # Option A: Keep RSS auto-discovery in <head> and link in footer, not topbar or mobile drawer
        self.assertNotContains(res, 'class="topbar-link"')
        self.assertNotContains(res, 'class="drawer-chip-link"')
        self.assertContains(res, 'type="application/rss+xml"')
        self.assertContains(res, f'<a href="{reverse("news:rss_feed")}">RSS Feed</a>')

        rss_res = self.client.get(reverse('news:rss_feed'))
        self.assertEqual(rss_res.status_code, 200)
        self.assertIn('application/rss+xml', rss_res['Content-Type'])
        self.assertContains(rss_res, 'Published Story')
        self.assertNotContains(rss_res, 'Secret Draft Story')
        # Public pages must not disclose tech stack or link API docs/sitemap
        self.assertNotContains(res, 'JSON API Docs')
        self.assertNotContains(res, 'Django + DRF')
        self.assertNotContains(res, 'Newsroom &amp; API')
        self.assertNotContains(res, 'XML Sitemap')
        self.assertNotContains(res, '/api/docs/')

        robots = self.client.get('/robots.txt')
        self.assertEqual(robots.status_code, 200)
        self.assertContains(robots, 'Disallow: /api/docs/')
        self.assertContains(robots, 'Disallow: /api/schema/')

    def test_performance_preload_gzip_favicon_and_a11y_attributes(self):
        fav = self.client.get('/favicon.ico')
        self.assertEqual(fav.status_code, 200)
        self.assertIn('image/svg+xml', fav['Content-Type'])

        Article.objects.filter(status=Article.Status.PUBLISHED).update(
            external_image_url='https://example.com/hero.jpg',
        )
        res = self.client.get(reverse('news:home'), HTTP_ACCEPT_ENCODING='gzip')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get('Content-Encoding'), 'gzip')
        body = gzip.decompress(res.content).decode('utf-8')
        self.assertIn('<link rel="preload" as="image" href="https://example.com/hero.jpg" fetchpriority="high">', body)
        self.assertIn('fetchpriority="high" decoding="async"', body)
        self.assertIn('aria-hidden="true" tabindex="-1"', body)

        # Responsive srcset + preload imagesrcset and zero mobile tap highlight CSS
        Article.objects.filter(status=Article.Status.PUBLISHED).update(
            external_image_url='https://th-i.thgim.com/public/news/test/alternates/LANDSCAPE_1200/hero.jpg',
        )
        srcset_res = self.client.get(reverse('news:home'))
        self.assertContains(srcset_res, 'imagesrcset=')
        self.assertContains(srcset_res, 'LANDSCAPE_320/hero.jpg 320w')

        css_res = self.client.get('/static/css/bharat.css')
        self.assertEqual(css_res.status_code, 200)
        css_text = b''.join(css_res.streaming_content).decode('utf-8') if css_res.streaming else css_res.content.decode('utf-8')
        self.assertIn('-webkit-tap-highlight-color: transparent', css_text)
        self.assertIn('touch-action: manipulation', css_text)

        login_res = self.client.get(reverse('dashboard:login'))
        self.assertContains(login_res, '-webkit-tap-highlight-color: transparent')

    def test_freshness_endpoint_language_cookie_and_hindi_ui(self):
        fresh = self.client.get(reverse('news:freshness'))
        self.assertEqual(fresh.status_code, 200)
        self.assertEqual(fresh['Cache-Control'], 'no-store')
        self.assertGreater(fresh.json()['latest_id'], 0)

        # Open redirect guard on next param
        unsafe = self.client.get(reverse('news:set_language', kwargs={'lang_code': 'hi'}) + '?next=//evil.example/phish')
        self.assertEqual(unsafe.status_code, 302)
        self.assertEqual(unsafe['Location'], '/')
        self.assertEqual(unsafe.cookies['bn_lang'].value, 'hi')

        target = Article.objects.filter(status=Article.Status.PUBLISHED).first()
        target.title_hi = 'संसद का शीतकालीन सत्र समाचार'
        target.excerpt_hi = 'सारांश हिंदी में'
        target.brief_summary_hi = 'संक्षिप्त हिंदी समाचार'
        target.content_hi = '<p>पूर्ण हिंदी समाचार विवरण।</p>'
        target.save()

        hi_home = self.client.get(reverse('news:home'))
        self.assertEqual(hi_home.status_code, 200)
        self.assertContains(hi_home, '<html lang="hi">')
        self.assertContains(hi_home, 'ताज़ा खबरें')
        self.assertContains(hi_home, 'संसद का शीतकालीन सत्र समाचार')

        hi_detail = self.client.get(target.get_absolute_url())
        self.assertContains(hi_detail, 'पूर्ण हिंदी समाचार विवरण।')
        self.assertContains(hi_detail, '"hi"')

        hi_briefs = self.client.get(reverse('news:briefs'))
        self.assertContains(hi_briefs, 'संक्षिप्त हिंदी समाचार')

    @override_settings(TESTING=False, AUTO_TRANSLATE_ON_VIEW=True, AUTO_SYNC_ON_REQUEST=False)
    @patch('apps.core.translator.trigger_background_hindi_warmup')
    @patch('apps.core.translator.requests.Session.get')
    def test_auto_translator_caches_hindi_and_sanitizes_html(self, mock_get, mock_warmup):
        story = Article.objects.filter(status=Article.Status.PUBLISHED).first()

        def translate_part(part):
            if 'Detailed story body' in part and story.title not in part:
                return 'अनुवादित अनुच्छेद<script>alert(1)</script>'
            if part == story.title:
                return 'अनुवादित शीर्षक'
            return 'अनुवादित सारांश'

        def fake_translate(*_args, **kwargs):
            q = (kwargs.get('params') or {}).get('q', '')
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            segments = q.split('\n<901>\n')
            translated = '\n<901>\n'.join(translate_part(seg) for seg in segments)
            resp.json.return_value = [[[translated, q, None, None]]]
            return resp

        mock_get.side_effect = fake_translate

        res1 = self.client.get(story.get_absolute_url() + '?lang=hi')
        self.assertEqual(res1.status_code, 200)
        self.assertContains(res1, 'अनुवादित शीर्षक')
        self.assertNotContains(res1, '<script>alert(1)</script>')

        story.refresh_from_db()
        self.assertEqual(story.title_hi, 'अनुवादित शीर्षक')
        self.assertIn('अनुवादित अनुच्छेद', story.content_hi)
        self.assertNotIn('<script>', story.content_hi)
        self.assertIsNotNone(story.hindi_translated_at)
        first_call_count = mock_get.call_count
        # Batched summary + excerpt prefix reuse + single-chunk body -> <= 3 round-trips
        self.assertGreaterEqual(first_call_count, 2)
        self.assertLessEqual(first_call_count, 3)

        # Second load serves purely from DB cache with zero external translation HTTP calls
        res2 = self.client.get(story.get_absolute_url() + '?lang=hi')
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(mock_get.call_count, first_call_count)

    @override_settings(TESTING=False, AUTO_TRANSLATE_ON_VIEW=True, AUTO_SYNC_ON_REQUEST=False)
    @patch('apps.core.translator.trigger_background_hindi_warmup')
    @patch('apps.core.translator.requests.Session.get')
    def test_feed_and_briefs_stay_nonblocking_on_uncached_hindi(self, mock_get, mock_warmup):
        Article.objects.filter(status=Article.Status.PUBLISHED).update(
            external_image_url='https://example.com/cat-lead.jpg',
        )
        cat_url = self.nat.get_absolute_url()
        for url in (reverse('news:home') + '?lang=hi', cat_url + '?lang=hi', reverse('news:briefs') + '?lang=hi'):
            res = self.client.get(url)
            self.assertEqual(res.status_code, 200)
            self.assertContains(res, 'data-hi-pending="1"')

        self.assertEqual(mock_get.call_count, 0)
        self.assertEqual(mock_warmup.call_count, 3)

        cat_res = self.client.get(cat_url + '?lang=hi')
        self.assertContains(cat_res, '<link rel="preload" as="image" href="https://example.com/cat-lead.jpg" fetchpriority="high">')
        briefs_res = self.client.get(reverse('news:briefs') + '?lang=hi')
        self.assertContains(briefs_res, '<link rel="preload" as="image" href="https://example.com/cat-lead.jpg" fetchpriority="high">')

    @patch('apps.core.translator.requests.Session.get')
    def test_translate_articles_command_populates_db_cache(self, mock_get):
        def fake_cmd_translate(*_args, **kwargs):
            q = (kwargs.get('params') or {}).get('q', '')
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            translated = '\n<901>\n'.join('हिंदी अनुवाद' for _ in q.split('\n<901>\n'))
            resp.json.return_value = [[[translated, q, None, None]]]
            return resp

        mock_get.side_effect = fake_cmd_translate
        call_command('translate_articles', limit=20)
        self.assertFalse(Article.objects.published().filter(title_hi='').exists())


class ClusteringBriefsAndTrustTests(TestCase):
    def setUp(self):
        self.nat = Category.objects.get(name='National')

    def test_multi_source_clustering_and_verified_filter(self):
        a1 = Article.objects.create(
            title='ISRO launches Gaganyaan orbital test vehicle from Sriharikota',
            category=self.nat,
            content='<p>First source report on Gaganyaan launch.</p>',
            source_type=Article.SourceType.RSS,
            source_name='The Hindu',
            source_url='https://example.com/hindu-isro',
            status=Article.Status.PUBLISHED,
        )
        a2 = Article.objects.create(
            title='Gaganyaan orbital test vehicle launched by ISRO in Sriharikota',
            category=self.nat,
            content='<p>Second outlet confirms launch success.</p>',
            source_type=Article.SourceType.RSS,
            source_name='NDTV',
            source_url='https://example.com/ndtv-isro',
            status=Article.Status.PUBLISHED,
        )
        a3 = Article.objects.create(
            title='SHOCKING SECRET EXPOSED TRUTH ABOUT RANDOM RUMOR!!',
            category=self.nat,
            content='<p>Unverified rumor text.</p>',
            source_type=Article.SourceType.RSS,
            source_name='Random Blog',
            source_url='https://example.com/rumor-1',
            status=Article.Status.PUBLISHED,
        )

        cluster_and_score_article(a1)
        cluster_and_score_article(a2)
        cluster_and_score_article(a3)

        a1.refresh_from_db()
        a2.refresh_from_db()
        a3.refresh_from_db()

        self.assertEqual(a1.cluster_id, a2.cluster_id)
        self.assertEqual(a1.verification_status, Article.VerificationStatus.MULTI_SOURCE)
        self.assertGreaterEqual(a1.credibility_score, 76)
        # Single-source article must NOT create an orphan StoryCluster row
        self.assertIsNone(a3.cluster_id)
        self.assertEqual(StoryCluster.objects.count(), 1)
        self.assertEqual(a3.verification_status, Article.VerificationStatus.UNVERIFIED)
        self.assertLess(a3.credibility_score, 50)
        self.assertIn('sensationalist', a3.fact_check_notes.lower())
        self.assertNotIn('Phase 2', a3.fact_check_notes)

        # Briefs page supports category filter and includes stories
        briefs_res = self.client.get(reverse('news:briefs') + f'?category={self.nat.slug}')
        self.assertEqual(briefs_res.status_code, 200)
        self.assertContains(briefs_res, 'Compare Coverage across 2 Outlets')

        # Verified filter + legacy ?category= param preserve category on links
        ver_res = self.client.get(reverse('news:home') + f'?category={self.nat.slug}&verified=1')
        self.assertContains(ver_res, a1.title)
        self.assertNotContains(ver_res, a3.title)

        # cluster_all_published cleanly re-clusters without leaving orphan clusters
        self.assertEqual(cluster_all_published(), 3)
        self.assertEqual(StoryCluster.objects.count(), 1)

        # Homepage renders sticky header+nav chrome, dailyBriefingData JSON script, local HTMX, and Play button
        home_res = self.client.get(reverse('news:home'))
        self.assertContains(home_res, 'class="site-sticky-bar"')
        self.assertContains(home_res, 'id="playDailyBriefingBtn"')
        self.assertContains(home_res, 'id="dailyBriefingData"')
        self.assertNotContains(home_res, 'featured_stack')
        self.assertNotContains(home_res, 'unpkg.com')
        self.assertEqual(self.client.get('/static/js/bharat-audio.js').status_code, 200)
        self.assertEqual(self.client.get('/static/js/htmx.min.js').status_code, 200)

        # Article detail embeds JSON audio payload and avoids deferred window.BharatAudio inline race
        detail_res = self.client.get(a1.get_absolute_url())
        self.assertContains(detail_res, 'id="listenArticleBtn"')
        self.assertContains(detail_res, 'id="articleAudioData"')
        self.assertNotContains(detail_res, 'if (listenBtn && window.BharatAudio)')

    def test_queryset_delete_removes_uploaded_media_file(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                buf = BytesIO()
                Image.new('RGB', (400, 300), color='navy').save(buf, format='JPEG')
                optimized = optimize_uploaded_image(
                    SimpleUploadedFile('cover.jpg', buf.getvalue(), content_type='image/jpeg')
                )
                art = Article.objects.create(
                    title='Media Cleanup Check',
                    category=self.nat,
                    content='<p>Body</p>',
                    image=optimized,
                    status=Article.Status.PUBLISHED,
                )
                file_path = art.image.path
                import os
                self.assertTrue(os.path.exists(file_path))
                Article.objects.filter(pk=art.pk).delete()
                self.assertFalse(os.path.exists(file_path))

    def test_views_count_deduped_per_session_and_htmx_ticker_syncs(self):
        a1 = Article.objects.create(
            title='ISRO announces Chandrayaan sample return timeline',
            category=self.nat,
            content='<p>Source one.</p>',
            source_type=Article.SourceType.RSS,
            source_name='The Hindu',
            source_url='https://example.com/ch-1',
            status=Article.Status.PUBLISHED,
        )
        a2 = Article.objects.create(
            title='Chandrayaan sample return timeline announced by ISRO',
            category=self.nat,
            content='<p>Source two.</p>',
            source_type=Article.SourceType.RSS,
            source_name='NDTV',
            source_url='https://example.com/ch-2',
            status=Article.Status.PUBLISHED,
        )
        single = Article.objects.create(
            title='Single outlet municipal road notice',
            category=self.nat,
            content='<p>Only one source.</p>',
            source_type=Article.SourceType.RSS,
            source_name='Local Wire',
            source_url='https://example.com/local-1',
            status=Article.Status.PUBLISHED,
        )
        cluster_and_score_article(a1)
        cluster_and_score_article(a2)
        cluster_and_score_article(single)

        url = a1.get_absolute_url()
        self.client.get(url)
        self.client.get(url)
        self.client.get(url, HTTP_USER_AGENT='Googlebot/2.1')
        a1.refresh_from_db()
        self.assertEqual(a1.views_count, 1)

        htmx_ver = self.client.get(reverse('news:home') + '?verified=1', HTTP_HX_REQUEST='true')
        self.assertEqual(htmx_ver.status_code, 200)
        self.assertContains(htmx_ver, 'class="ticker"')
        self.assertContains(htmx_ver, a1.title)
        self.assertNotContains(htmx_ver, single.title)

    def test_manual_verification_override_is_preserved(self):
        article = Article.objects.create(
            title='Manual Fact Checked Policy Update',
            category=self.nat,
            content='<p>Verified official policy notification.</p>',
            verification_status=Article.VerificationStatus.VERIFIED_TRUE,
            credibility_score=95,
            fact_check_notes='Verified against official Gazette.',
            status=Article.Status.PUBLISHED,
        )
        cluster_and_score_article(article)
        article.refresh_from_db()
        self.assertEqual(article.verification_status, Article.VerificationStatus.VERIFIED_TRUE)
        self.assertEqual(article.credibility_score, 95)
