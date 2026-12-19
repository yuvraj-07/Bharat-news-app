import hmac

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.ingestion.services import sync_news


@csrf_exempt
@require_POST
def internal_sync_view(request):
    """Protected webhook endpoint triggered every 6 hours by GitHub Actions or external cron."""
    expected = (getattr(settings, 'SYNC_SECRET', '') or '').strip()
    provided = (request.headers.get('X-Sync-Secret') or '').strip()

    if not expected or not hmac.compare_digest(expected, provided):
        return JsonResponse({'success': False, 'message': 'Forbidden'}, status=403)

    provider = (request.GET.get('provider') or 'all').strip()
    log = sync_news(provider)
    return JsonResponse(
        {
            'success': log.status != 'failed',
            'provider': log.provider,
            'status': log.status,
            'fetched': log.fetched_count,
            'inserted': log.inserted_count,
            'skipped_duplicates': log.skipped_duplicates,
            'error_message': log.error_message,
        }
    )
