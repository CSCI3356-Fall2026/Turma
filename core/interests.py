"""The interest vocabulary students pick from (onboarding step 3 and Edit profile).

Deliberately broad so almost everyone fits several, and so niche clubs still map to something
(a chess club is "Board Games", an a cappella group is "Music"). Interests are stored as these exact
label strings on users, clubs and post tags, so the labels are the vocabulary: renaming one needs a
data migration (see LEGACY_INTERESTS and accounts/migrations/0004).

Each interest belongs to one theme. Matching gives full credit for a shared interest and a smaller
amount for a shared theme (see theme_overlap), so "Running" and "Fitness" still count as related.
"""

MIN_INTERESTS = 3   # a student must pick at least this many (onboarding and Edit profile)
MAX_INTERESTS = 10  # keeps each pick meaningful for ranking

INTEREST_THEMES: dict[str, list[str]] = {
    "Sports & fitness": ["Fitness", "Running", "Sports", "Intramurals", "Outdoors"],
    "Arts & creativity": ["Music", "Theater", "Dance", "Art", "Photography", "Writing", "Crafts & DIY", "Fashion"],
    "Tech & science": ["Coding", "AI", "Engineering", "Robotics", "Research", "Medicine", "Environment"],
    "Business & careers": ["Entrepreneurship", "Finance", "Marketing", "Law", "Government", "Education"],
    "Service & community": ["Volunteering", "Social Justice", "Culture", "Faith & Spirituality", "Leadership"],
    "Games & fandom": ["Video Games", "Board Games", "Anime", "Comics"],
    "Ideas & the world": ["Literature", "Politics", "Philosophy", "History", "Travel", "Study Abroad"],
    "Social & lifestyle": ["Food & Cooking", "Wellness", "Animals", "Parties", "Social Events"],
}

INTERESTS: list[str] = [i for group in INTEREST_THEMES.values() for i in group]
THEME_OF: dict[str, str] = {i: theme for theme, group in INTEREST_THEMES.items() for i in group}

# Old (pre-2026-10-27) flat list -> current vocabulary. Used by the data migration.
LEGACY_INTERESTS = {
    "Live music": "Music", "Running": "Running", "CS": "Coding", "Data science": "AI", "Theatre": "Theater",
    "Service": "Volunteering", "Ski": "Outdoors", "Finance": "Finance", "Photography": "Photography",
    "Pre-med": "Medicine", "Intramurals": "Intramurals", "Entrepreneurship": "Entrepreneurship", "Sports": "Sports",
}


def upgrade_interests(values: list[str]) -> list[str]:
    """Map a stored list from the old vocabulary to the current one: renamed, de-duplicated, unknowns dropped."""
    out: list[str] = []
    for v in values or []:
        new = LEGACY_INTERESTS.get(v, v)
        if new in THEME_OF and new not in out:
            out.append(new)
    return out


def theme_overlap(a, b) -> int:
    """Themes two interest sets share WITHOUT already sharing an exact interest in that theme.
    A soft signal: it helps when someone has picked few interests or only related ones."""
    a, b = set(a), set(b)
    themes_a = {THEME_OF[i] for i in a if i in THEME_OF}
    themes_b = {THEME_OF[i] for i in b if i in THEME_OF}
    exact = {THEME_OF[i] for i in a & b if i in THEME_OF}
    return len((themes_a & themes_b) - exact)


def themed_chips(selected) -> list[dict]:
    """[{theme, chips: [{name, on}]}] for the picker, in theme order."""
    selected = set(selected)
    return [
        {"theme": theme, "chips": [{"name": i, "on": i in selected} for i in group]}
        for theme, group in INTEREST_THEMES.items()
    ]
