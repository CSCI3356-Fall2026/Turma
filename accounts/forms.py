"""Validation for the profile fields shared by onboarding step 2 and Edit profile (spec §8.2)."""

from core.constants import CLASS_YEARS, INTERESTS, MAJORS, MINORS

SAME_SUBJECT = "Pick a different subject than your major."


def clean_year_major(post) -> tuple[dict, dict]:
    """Class year + major (required), second major + minor (optional, must differ)."""
    data = {
        "class_year": post.get("class_year", "").strip(),
        "major": post.get("major", "").strip(),
        "second_major": post.get("second_major", "").strip(),
        "minor": post.get("minor", "").strip(),
    }
    errors: dict[str, str] = {}
    if data["class_year"] not in CLASS_YEARS:
        errors["class_year"] = "Pick your class year."
    if data["major"] not in MAJORS:
        errors["major"] = "Choose a major."
    if data["second_major"] and data["second_major"] not in MAJORS:
        data["second_major"] = ""
    if data["minor"] and data["minor"] not in MINORS:
        data["minor"] = ""
    if data["second_major"] and data["second_major"] == data["major"]:
        errors["second_major"] = SAME_SUBJECT
    if data["minor"] and data["minor"] in (data["major"], data["second_major"]):
        errors["minor"] = SAME_SUBJECT
    return data, errors


def clean_interests(post) -> list[str]:
    picked = set(post.getlist("interests"))
    return [i for i in INTERESTS if i in picked]


def clean_profile(post) -> tuple[dict, dict]:
    """Edit profile: name, year/major fields, bio (≤ 160), interests, optional privacy levels."""
    data, errors = clean_year_major(post)
    name = " ".join(post.get("name", "").split())
    if not name:
        errors["name"] = "Add your name."
    elif len(name) > 80:
        errors["name"] = "Use 80 characters or fewer."
    bio = post.get("bio", "").strip()
    if len(bio) > 160:
        errors["bio"] = "Keep your bio to 160 characters."
    data.update(name=name, bio=bio, interests=clean_interests(post))
    for key in ("privacy_bio_interests", "privacy_major_minor"):
        if post.get(key) in ("everyone", "bc", "connections"):
            data[key] = post.get(key)
    return data, errors
