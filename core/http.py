"""Response helpers shared by every view.

Every mutating view ends with `done(...)`. It answers fetch() requests from turma.js with JSON
and plain form posts with a redirect + toast, so every action works with or without JavaScript.
"""

from typing import Any

from django.contrib import messages
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.template.loader import render_to_string
from django.utils.http import url_has_allowed_host_and_scheme


def is_ajax(request: HttpRequest) -> bool:
    return request.headers.get("X-Requested-With") == "fetch"


def safe_next(request: HttpRequest, url: str | None, fallback: str = "/") -> str:
    if url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}):
        return url
    return fallback


def back_url(request: HttpRequest, fallback: str = "/") -> str:
    return safe_next(request, request.POST.get("next") or request.headers.get("Referer"), fallback)


def done(
    request: HttpRequest,
    *,
    toast: str | None = None,
    error: str | None = None,
    redirect: str | None = None,
    status: int | None = None,
    **data: Any,
) -> HttpResponse:
    """Finish a mutation.

    fetch():  {"ok": bool, "toast": str, "error": str, "redirect": url, ...data}
    form:     toast/error → Django message (shown as the global toast), then redirect
              (to `redirect`, else the `next` field, else the Referer).
    """
    if is_ajax(request):
        body = {"ok": error is None, "toast": toast, "error": error, "redirect": redirect, **data}
        return JsonResponse(body, status=status or (400 if error else 200))
    if error:
        messages.error(request, error)
    elif toast:
        messages.success(request, toast)
    return HttpResponseRedirect(redirect or back_url(request))


def render_fragment(template: str, context: dict[str, Any], request: HttpRequest) -> str:
    return render_to_string(template, context, request=request)
