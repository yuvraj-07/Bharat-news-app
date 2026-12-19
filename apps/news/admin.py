from django.contrib import admin

from apps.news.models import Article, Category, StoryCluster


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'is_protected', 'created_at')
    search_fields = ('name',)
    prepopulated_fields = {'slug': ('name',)}


@admin.register(StoryCluster)
class StoryClusterAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'updated_at')
    search_fields = ('title',)


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'category',
        'source_type',
        'verification_status',
        'credibility_score',
        'status',
        'published_at',
    )
    list_filter = ('status', 'source_type', 'verification_status', 'category', 'is_featured', 'is_breaking')
    search_fields = ('title', 'excerpt', 'source_name')
    prepopulated_fields = {'slug': ('title',)}
    date_hierarchy = 'published_at'
