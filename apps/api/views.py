from django.db.models import Count, Q
from django.http import Http404
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import generics
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.pagination import BharatNewsPagination
from apps.api.serializers import (
    ArticleDetailSerializer,
    ArticleListSerializer,
    CategorySerializer,
    SiteSettingsSerializer,
)
from apps.core.i18n import normalize_lang, translate_category_name
from apps.core.models import SiteSettings
from apps.core.translator import localize_articles
from apps.news.models import Article, Category


class ApiIndexView(APIView):
    """API discovery endpoint for web & Java Android consumers."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        endpoints = {
            'news_list': request.build_absolute_uri('/api/v1/news/'),
            'news_detail': request.build_absolute_uri('/api/v1/news/{slug_or_id}/'),
            'categories': request.build_absolute_uri('/api/v1/categories/'),
            'settings': request.build_absolute_uri('/api/v1/settings/'),
        }
        if request.user and request.user.is_staff:
            endpoints['swagger_docs'] = request.build_absolute_uri('/api/docs/')
            endpoints['openapi_schema'] = request.build_absolute_uri('/api/schema/')
        return Response(
            {
                'success': True,
                'name': f'{SiteSettings.load().site_name} API',
                'version': '2.1',
                'endpoints': endpoints,
            }
        )


class NewsListAPIView(generics.ListAPIView):
    serializer_class = ArticleListSerializer
    pagination_class = BharatNewsPagination

    def get_queryset(self):
        qs = Article.objects.published().with_source_counts()
        params = self.request.query_params

        category = (params.get('category') or '').strip()
        if category:
            qs = qs.filter(Q(category__slug__iexact=category) | Q(category__name__iexact=category))

        q = (params.get('q') or '').strip()
        if q:
            qs = qs.search(q)

        source_type = (params.get('source_type') or '').strip()
        if source_type in {Article.SourceType.MANUAL, Article.SourceType.API, Article.SourceType.RSS}:
            qs = qs.filter(source_type=source_type)

        if params.get('featured') in {'1', 'true', 'yes'}:
            qs = qs.filter(is_featured=True)
        if params.get('breaking') in {'1', 'true', 'yes'}:
            qs = qs.filter(is_breaking=True)
        if params.get('verified') in {'1', 'true', 'yes'}:
            qs = qs.filter(
                verification_status__in=[
                    Article.VerificationStatus.MULTI_SOURCE,
                    Article.VerificationStatus.VERIFIED_TRUE,
                ]
            )

        return qs

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        items = list(page) if page is not None else list(queryset)
        lang = normalize_lang(request.query_params.get('lang'))
        if lang == 'hi' and items:
            localize_articles(items, 'hi', translate_body=False, max_live_translations=20, blocking=False)
        serializer = self.get_serializer(items, many=True)
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response({'success': True, 'data': serializer.data})


class NewsDetailAPIView(generics.RetrieveAPIView):
    serializer_class = ArticleDetailSerializer

    def get_object(self):
        lookup = self.kwargs['lookup']
        qs = Article.objects.published().with_source_counts()
        if lookup.isascii() and lookup.isdigit():
            article = qs.filter(pk=int(lookup)).first()
        else:
            article = qs.filter(slug=lookup).first()
        if article is None:
            raise Http404('Published article not found.')
        return article

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        lang = normalize_lang(request.query_params.get('lang'))
        if lang == 'hi':
            localize_articles([instance], 'hi', translate_body=True, max_live_translations=1)
        serializer = self.get_serializer(instance)
        return Response({'success': True, 'data': serializer.data})


class CategoryListAPIView(generics.ListAPIView):
    serializer_class = CategorySerializer

    def get_queryset(self):
        return (
            Category.objects.annotate(
                articles_count=Count(
                    'articles',
                    filter=Q(articles__status=Article.Status.PUBLISHED),
                )
            )
            .filter(articles_count__gt=0)
            .order_by('name')
        )

    def list(self, request, *args, **kwargs):
        queryset = list(self.get_queryset())
        lang = normalize_lang(request.query_params.get('lang'))
        serializer = self.get_serializer(queryset, many=True)
        data = serializer.data
        if lang == 'hi':
            for row in data:
                row['name'] = translate_category_name(row['name'], 'hi')
        return Response({'success': True, 'data': data})


class SiteSettingsAPIView(APIView):
    serializer_class = SiteSettingsSerializer

    @extend_schema(responses=SiteSettingsSerializer)
    def get(self, request):
        serializer = SiteSettingsSerializer(SiteSettings.load(), context={'request': request})
        return Response({'success': True, 'data': serializer.data})
