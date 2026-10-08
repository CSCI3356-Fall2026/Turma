"""Photos for the demo data (static/img/seed/<kind>/<id>.jpg).

Seeded events, listings, clubs and posts have no uploaded image, so pages would show the colored
gradient placeholders. If a photo exists for an object's id here, models use it instead. Real
uploads (event flyers, listing photos, post images) always win. Credits: /credits.
"""

from pathlib import Path

from django.conf import settings
from django.templatetags.static import static

SEED_DIR = Path(settings.BASE_DIR) / "static" / "img" / "seed"


def seed_image(kind: str, key: str) -> str:
    """Static URL of the demo photo for this object, or "" if there isn't one."""
    if (SEED_DIR / kind / f"{key}.jpg").exists():
        return static(f"img/seed/{kind}/{key}.jpg")
    return ""


# Seeded posts whose picture is about a specific event (otherwise: the post's event, then its club).
POST_PHOTOS = {
    "p_maya": ("events", "e_marathon"),
    "p_priya_n": ("events", "e_kaggle"),
    "p_fans": ("events", "e_watch"),
}
