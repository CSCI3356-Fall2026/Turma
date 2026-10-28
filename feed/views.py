"""Homepage and student post composer."""
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import path

from core.constants import FILTER_INTERESTS
from core.fmt import first_name, greeting
from core.http import done, is_ajax, render_fragment
from accounts.services import major_line
from . import services as svc

TABS = ("all", "friends", "suggested")
TAB_LIST = [("all", "All"), ("friends", "Friends"), ("suggested", "Suggested")]
FILTERS_KEY = "home_filters"


def _post_form(me, data=None, errors=None):
    data = data or {}
    return {"body": data.get("body", ""), "link": data.get("link", ""),
        "tags": data.get("tags", []), "errors": errors or {},
        "interests": list(FILTER_INTERESTS), "me_first": first_name(me.name)}


def home(request, compose_form=None):
    if request.GET.get("f") == "1":
        request.session[FILTERS_KEY] = svc.HomeFilters(
            interests=[i for i in FILTER_INTERESTS if i in request.GET.getlist("interest")]).as_dict()
        tab = request.GET.get("tab")
        return redirect(f"/?tab={tab}" if tab in ("friends", "suggested") else "/")
    me = request.user
    tab = request.GET.get("tab") if request.GET.get("tab") in TABS else "all"
    filters = svc.HomeFilters.from_dict(request.session.get(FILTERS_KEY))
    failed = getattr(request, "fail_mode", False)
    return render(request, "feed/home.html", {
        "tab": tab, "tab_list": TAB_LIST, "filters": filters,
        "greeting_line": f"{greeting()}, {first_name(me.name)}", "profile_line": major_line(me),
        "interest_chips": list(FILTER_INTERESTS),
        "compose": compose_form or _post_form(me),
        "compose_open": compose_form is not None or request.GET.get("compose") == "1",
        "profcard_line": " · ".join(x for x in [f"{me.major} major" if me.major else "", ", ".join(me.interests)] if x),
        "failed": failed,
        **{f"posts_{key}": [] if failed else svc.home_posts(me, key, filters) for key in TABS},
    })


def post_new(request):
    me = request.user
    if request.method == "POST":
        data = {"body": request.POST.get("body", ""), "link": request.POST.get("link", ""),
            "tags": [i for i in FILTER_INTERESTS if i in request.POST.getlist("tags")]}
        post = svc.NewPost(body=data["body"], link=data["link"], interest_tags=data["tags"])
        errors = svc.validate_post(post)
        if not errors:
            svc.create_post(me, post)
            if is_ajax(request):
                messages.success(request, "Posted to BC")
                return done(request, redirect="/")
            return done(request, toast="Posted to BC", redirect="/")
        form = _post_form(me, data, errors)
        if is_ajax(request):
            prefix = "d" if request.POST.get("src") == "home" else "m"
            html = render_fragment("feed/_post_form.html", {"form": form, "p": prefix}, request)
            return done(request, replace={f"#{prefix}-post-form": html})
        if request.POST.get("src") == "home":
            return home(request, compose_form=form)
        return render(request, "feed/post_new.html", {"form": form}, status=400)
    return render(request, "feed/post_new.html", {"form": _post_form(me)})


urlpatterns = [path("", home, name="home"), path("post/new", post_new, name="post_new")]
