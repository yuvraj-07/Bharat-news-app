from django.urls import path

from apps.dashboard import views

app_name = 'dashboard'

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('', views.dashboard_home, name='index'),
    path('news/', views.news_list, name='news_list'),
    path('news/new/', views.news_edit, name='news_create'),
    path('news/<int:pk>/edit/', views.news_edit, name='news_edit'),
    path('news/<int:pk>/delete/', views.news_delete, name='news_delete'),
    path('news/<int:pk>/status/', views.news_toggle_status, name='news_toggle_status'),
    path('categories/', views.categories_view, name='categories'),
    path('sync/', views.sync_center, name='sync_center'),
    path('settings/', views.settings_view, name='settings'),
    path('password/', views.change_password_view, name='password'),
    path('users/', views.users_view, name='users'),
]
