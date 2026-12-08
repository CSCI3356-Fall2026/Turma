"""Request middleware: demo modes and the sign-in / onboarding gate (spec §6 route guards)."""

from urllib.parse import quote

from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.contrib import messages

# /dev/login is public so it works signed out; the view itself refuses outside DEBUG on localhost.
PUBLIC_PREFIXES = ("/welcome", "/auth/", "/credits", "/static/", "/media/", "/admin", "/favicon", "/dev/login",
                   "/internal/cron/")  # the cron view checks its own secret


class DemoModesMiddleware:
    """`?fail=1` makes every data view render its error state and every mutation fail (so error
    states are testable); `?offline=1` shows the offline bar. Both stick for the session; `=0` clears."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        for flag in ("fail", "offline"):
            v = request.GET.get(flag)
            if v in ("0", "1"):
                request.session[flag] = v == "1"
        request.fail_mode = bool(request.session.get("fail"))  # type: ignore[attr-defined]
        request.offline = bool(request.session.get("offline"))  # type: ignore[attr-defined]
        if (
            request.fail_mode  # type: ignore[attr-defined]
            and request.method == "POST"
            and request.user.is_authenticated
            and not request.path.startswith(("/welcome", "/signout", "/dev/", "/admin"))
        ):
            msg = request.POST.get("_err") or "Couldn’t save. Try again."
            if request.headers.get("X-Requested-With") == "fetch":
                return JsonResponse({"ok": False, "error": msg}, status=503)
            messages.error(request, msg)
            return HttpResponseRedirect(request.headers.get("Referer") or request.path)
        return self.get_response(request)


class AuthGateMiddleware:
    """Send signed-out visitors to Welcome and resume onboarding for unfinished profiles."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        path = request.path
        user = request.user
        if not user.is_authenticated:
            if path.startswith(PUBLIC_PREFIXES):
                return self.get_response(request)
            if request.method == "GET":
                request.session["next"] = request.get_full_path()
            return HttpResponseRedirect(f"/welcome?next={quote(request.get_full_path())}")

        if path.startswith(("/static/", "/media/", "/admin", "/signout", "/dev/")):
            return self.get_response(request)
        resume = user.onboarding_path
        if resume:
            if path in ("/onboarding/year-major", "/onboarding/photo", resume):
                return self.get_response(request)
            if resume == "/onboarding/people":
                if path in ("/onboarding/interests", "/onboarding/done"):
                    return self.get_response(request)
                if request.method == "POST" and path.startswith("/people/") and path.endswith(("/connect", "/cancel")):
                    return self.get_response(request)
            return HttpResponseRedirect(resume)
        if path.startswith(("/welcome", "/onboarding")):
            return HttpResponseRedirect("/")

        return self.get_response(request)
