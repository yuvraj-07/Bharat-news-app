import html

from django.utils.html import strip_tags
from rest_framework import serializers

from apps.core.i18n import normalize_lang, translate_category_name
from apps.core.models import SiteSettings
from apps.news.models import Article, Category


class CategorySerializer(serializers.ModelSerializer):
    articles_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ['id', 'name', 'slug', 'articles_count']


class CoverageSourceSerializer(serializers.ModelSerializer):
    article_url = serializers.SerializerMethodField()

    class Meta:
        model = Article
        fields = ['id', 'title', 'slug', 'source_name', 'source_url', 'article_url', 'published_at']

    def get_article_url(self, obj) -> str:
        request = self.context.get('request')
        path = obj.get_absolute_url()
        return request.build_absolute_uri(path) if request else path


class ArticleListSerializer(serializers.ModelSerializer):
    """Lightweight payload for feed lists (omits full article body HTML)."""

    category = serializers.CharField(source='category.name', read_only=True)
    category_slug = serializers.CharField(source='category.slug', read_only=True)
    author_name = serializers.SerializerMethodField()
    image = serializers.SerializerMethodField()
    youtube_embed = serializers.CharField(source='youtube_embed_url', read_only=True)
    article_url = serializers.SerializerMethodField()
    reading_time_minutes = serializers.IntegerField(read_only=True)
    sources_count = serializers.SerializerMethodField()

    def _req_lang(self) -> str:
        request = self.context.get('request')
        if request is None:
            return 'en'
        query_lang = request.query_params.get('lang') if hasattr(request, 'query_params') else request.GET.get('lang')
        return normalize_lang(query_lang)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        lang = self._req_lang()
        data['lang'] = 'hi' if (lang == 'hi' and (instance.title_hi or '').strip()) else 'en'
        if lang == 'hi':
            data['category'] = translate_category_name(instance.category.name, 'hi')
            if (instance.title_hi or '').strip():
                data['title'] = instance.title_hi
            if (instance.excerpt_hi or '').strip():
                data['excerpt'] = instance.excerpt_hi
            if (instance.brief_summary_hi or '').strip():
                data['brief_summary'] = instance.brief_summary_hi
        return data

    class Meta:
        model = Article
        fields = [
            'id',
            'title',
            'title_hi',
            'slug',
            'category',
            'category_slug',
            'author_name',
            'excerpt',
            'brief_summary',
            'brief_summary_hi',
            'image',
            'youtube_url',
            'youtube_embed',
            'article_url',
            'source_type',
            'source_name',
            'source_url',
            'sources_count',
            'verification_status',
            'credibility_score',
            'checked_at',
            'status',
            'is_featured',
            'is_breaking',
            'reading_time_minutes',
            'views_count',
            'published_at',
            'created_at',
            'updated_at',
        ]

    def get_author_name(self, obj) -> str | None:
        if obj.author:
            return obj.author.get_full_name() or obj.author.username
        return None

    def get_image(self, obj) -> str | None:
        url = obj.display_image_url
        if not url:
            return None
        request = self.context.get('request')
        if request and url.startswith('/'):
            return request.build_absolute_uri(url)
        return url

    def get_article_url(self, obj) -> str:
        request = self.context.get('request')
        path = obj.get_absolute_url()
        return request.build_absolute_uri(path) if request else path

    def get_sources_count(self, obj) -> int:
        annotated = getattr(obj, 'source_coverage_count', None)
        if annotated is not None:
            return max(1, int(annotated))
        return obj.cluster_sources_count


class ArticleDetailSerializer(ArticleListSerializer):
    """Full article payload including body text, sanitized HTML, and outlet comparisons."""

    content_html = serializers.CharField(source='content', read_only=True)
    content = serializers.SerializerMethodField()
    related_coverage = serializers.SerializerMethodField()

    class Meta(ArticleListSerializer.Meta):
        fields = ArticleListSerializer.Meta.fields + [
            'content',
            'content_html',
            'fact_check_notes',
            'related_coverage',
        ]

    def get_content(self, obj) -> str:
        lang = self._req_lang()
        raw = obj.content_hi if (lang == 'hi' and (obj.content_hi or '').strip()) else obj.content
        return html.unescape(strip_tags(raw or '')).strip()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if self._req_lang() == 'hi' and (instance.content_hi or '').strip():
            data['content_html'] = instance.content_hi
        return data

    def get_related_coverage(self, obj) -> list[dict]:
        if not obj.cluster_id:
            return []
        siblings = (
            Article.objects.published()
            .filter(cluster_id=obj.cluster_id)
            .exclude(pk=obj.pk)
        )
        return CoverageSourceSerializer(siblings, many=True, context=self.context).data


class SiteSettingsSerializer(serializers.ModelSerializer):
    logo_url = serializers.SerializerMethodField()

    class Meta:
        model = SiteSettings
        fields = [
            'site_name',
            'tagline',
            'logo_url',
            'primary_color',
            'secondary_color',
            'meta_description',
            'footer_text',
            'contact_email',
        ]

    def get_logo_url(self, obj) -> str | None:
        url = obj.resolved_logo_url
        if not url:
            return None
        request = self.context.get('request')
        if request and url.startswith('/'):
            return request.build_absolute_uri(url)
        return url
