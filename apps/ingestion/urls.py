from django.urls import path

from apps.ingestion import views

app_name = 'ingestion'

urlpatterns = [
    path('sync-news/', views.internal_sync_view, name='internal_sync'),
]
