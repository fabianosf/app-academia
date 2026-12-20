"""Aggregate HTTP failures without collecting URLs, request bodies or credentials."""
import logging
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger("billing")


class ErrorMetricsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if 500 <= response.status_code < 600:
            try:
                now = timezone.now()
                key = f"ops:5xx:{int(now.timestamp()) // 3600}"
                cache.add(key, 0, 90000)
                cache.incr(key)
                cache.set("ops:last_5xx", now.isoformat(), 90000)
            except Exception:
                logger.warning("Não foi possível registrar métrica de erro HTTP.")
        return response
