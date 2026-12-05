"""Deletes the flyer images of events that ended more than 30 days ago, without a scheduled job.
The events themselves (and their RSVPs) are kept for analytics.

events.services.strip_flyers_if_due() runs at most once an hour per process, so most requests
only compare two times. A failure is logged and never breaks the page; the next due request (or
`manage.py strip_old_flyers`) tries again.
"""

import logging

from django.http import HttpRequest, HttpResponse

from . import services

log = logging.getLogger("turma.events")


class StripOldFlyersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        try:
            services.strip_flyers_if_due()
        except Exception:  # noqa: BLE001  (cleanup must never take a page down)
            log.exception("Stripping old event flyers failed")
        return self.get_response(request)
