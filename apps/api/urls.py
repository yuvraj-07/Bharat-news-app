from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAdminUser

from apps.api import views

app_name = 'api'

urlpatterns = [
    path('', views.ApiIndexView.as_view(), name='index'),
    path('v1/news/', views.NewsListAPIView.as_view(), name='news_list'),
    path('v1/news/<str:lookup>/', views.NewsDetailAPIView.as_view(), name='news_detail'),
    path('v1/categories/', views.CategoryListAPIView.as_view(), name='categories'),
    path('v1/settings/', views.SiteSettingsAPIView.as_view(), name='settings'),
    path(
        'schema/',
        SpectacularAPIView.as_view(
            authentication_classes=[SessionAuthentication],
            permission_classes=[IsAdminUser],
        ),
        name='schema',
    ),
    path(
        'docs/',
        SpectacularSwaggerView.as_view(
            url_name='api:schema',
            authentication_classes=[SessionAuthentication],
            permission_classes=[IsAdminUser],
        ),
        name='docs',
    ),
]
