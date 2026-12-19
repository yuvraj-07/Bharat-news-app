import math

from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from apps.core.models import SiteSettings


class BharatNewsPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'limit'
    max_page_size = 50

    def get_paginated_response(self, data):
        total = self.page.paginator.count
        limit = self.get_page_size(self.request) or self.page_size
        pages = max(1, math.ceil(total / limit))
        return Response(
            {
                'success': True,
                'site': SiteSettings.load().site_name,
                'pagination': {
                    'page': self.page.number,
                    'limit': limit,
                    'total': total,
                    'pages': pages,
                    'has_next': self.page.has_next(),
                    'has_previous': self.page.has_previous(),
                },
                'data': data,
            }
        )
