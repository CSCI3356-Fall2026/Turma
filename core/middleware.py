"""Request middleware: demo modes and the sign-in / onboarding gate (spec §6 route guards)."""

from urllib.parse import quote

from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.contrib import messages

# /dev/login is public so it works signed out; the view itself refuses outside DEBUG on localhost.
PUBLIC_PREFIXES = ("/welcome", "/auth/", "/credits", "/static/", "/media/", "/admin", "/favicon", "/dev/login")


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
    """Not signed in → /welcome (remembering the intended URL). Signed in without class year + major
    → onboarding step 2 (Home and every app route stay locked). Signed in and done → /welcome and
    /onboarding/* go to Home."""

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
        needs = user.needs_onboarding  # type: ignore[attr-defined]
        if needs and not path.startswith("/onboarding/year-major"):
            if path.startswith("/onboarding/photo"):
                return self.get_response(request)
            return HttpResponseRedirect("/onboarding/year-major")
        if path.startswith("/welcome"):
            return HttpResponseRedirect("/")
        if path.startswith("/onboarding") and user.onboarding_complete:  # type: ignore[attr-defined]
            return HttpResponseRedirect("/")

        return self.get_response(request)
