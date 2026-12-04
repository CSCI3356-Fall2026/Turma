"""Deletes events that ended more than 30 days ago, so it happens without a scheduled job.

events.services.purge_if_due() purges at most once an hour per process, so most requests only
compare two times. A failed purge is logged and never breaks the page; the next due request (or
`manage.py purge_past_events`) tries again.
"""

import logging

from django.http import HttpRequest, HttpResponse

from . import services

log = logging.getLogger("turma.events")


class PurgePastEventsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        try:
            services.purge_if_due()
        except Exception:  # noqa: BLE001  (cleanup must never take a page down)
            log.exception("Purging past events failed")
        return self.get_response(request)
