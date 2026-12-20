from django.conf import settings
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse
from django.urls import include, path, re_path
from django.views.static import serve

from apps.news.sitemaps import ArticleSitemap, CategorySitemap


FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" rx="14" fill="#111827"/>'
    '<text x="14" y="46" font-family="Georgia,serif" font-weight="800" font-size="38" fill="#ffffff">B</text>'
    '<circle cx="48" cy="43" r="5" fill="#e31e24"/>'
    '</svg>'
)


def favicon_ico(_request):
    response = HttpResponse(FAVICON_SVG, content_type='image/svg+xml')
    response['Cache-Control'] = 'public, max-age=86400'
    return response


def robots_txt(_request):
    lines = [
        'User-agent: *',
        'Allow: /',
        'Disallow: /control-room/',
        'Disallow: /django-admin/',
        'Disallow: /internal/',
        'Disallow: /api/docs/',
        'Disallow: /api/schema/',
    ]
    return HttpResponse('\n'.join(lines), content_type='text/plain')


sitemaps = {
    'articles': ArticleSitemap,
    'categories': CategorySitemap,
}

urlpatterns = [
    path('django-admin/', admin.site.urls),
    path('favicon.ico', favicon_ico, name='favicon_ico'),
    path('robots.txt', robots_txt, name='robots_txt'),
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}, name='django.contrib.sitemaps.views.sitemap'),
    path('control-room/', include('apps.dashboard.urls')),
    path('api/', include('apps.api.urls')),
    path('internal/', include('apps.ingestion.urls')),
    path('', include('apps.news.urls')),
]

if settings.DEBUG or getattr(settings, 'SERVE_MEDIA_LOCALLY', False):
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]
