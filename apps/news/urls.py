from django.urls import path

from apps.news import views
from apps.news.feeds import LatestNewsRssFeed

app_name = 'news'

urlpatterns = [
    path('', views.home, name='home'),
    path('freshness/', views.freshness_status, name='freshness'),
    path('lang/<str:lang_code>/', views.set_language, name='set_language'),
    path('briefs/', views.briefs_view, name='briefs'),
    path('category/<slug:slug>/', views.category_feed, name='category'),
    path('news/<slug:slug>/', views.article_detail, name='article_detail'),
    path('rss/', LatestNewsRssFeed(), name='rss_feed'),
]
