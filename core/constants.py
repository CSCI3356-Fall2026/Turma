"""Seed configuration lists (spec §9.9) and other fixed copy."""

INTERESTS = [
    "Live music", "Running", "CS", "Data science", "Theatre", "Service", "Ski", "Finance",
    "Photography", "Pre-med", "Intramurals", "Entrepreneurship", "Sports",
]
INTEREST_ICONS = {
    "Live music": "music",
    "Running": "run",
    "CS": "code",
    "Photography": "camera",
    "Intramurals": "ball",
}
# Interest chips used by Home filters and the New post form.
FILTER_INTERESTS = ["Running", "Live music", "CS", "Service", "Sports"]

MAJORS = [
    "Computer Science", "Economics", "Biology", "Mathematics", "Finance", "Communication", "Nursing",
    "Psychology", "History", "English", "Political Science", "Philosophy", "Studio Art",
    "Hispanic Studies", "Data Science", "Physics", "Undeclared",
]
MINORS = [m for m in MAJORS if m != "Undeclared"]
CLASS_YEARS = ["2026", "2027", "2028", "2029", "Grad"]

SAFE_SPOTS = [
    "O’Neill Library lobby",
    "Walsh lobby",
    "Lower lobby (Corcoran Commons)",
    "Mods gate",
    "Fulton Hall lobby",
    "Stokes lobby",
    "Newton Campus Trinity Chapel lot",
    "The Rat",
]
# Short spot + area shown on market tiles, derived from the meetup spot.
SPOT_SHORT = {
    "O’Neill Library lobby": ("O’Neill", "Middle"),
    "Walsh lobby": ("Walsh", "Lower"),
    "Lower lobby (Corcoran Commons)": ("Lower", "Lower"),
    "Mods gate": ("Mods", "Lower"),
    "Fulton Hall lobby": ("Fulton", "Middle"),
    "Stokes lobby": ("Stokes", "Middle"),
    "Newton Campus Trinity Chapel lot": ("Newton", "Newton"),
    "The Rat": ("The Rat", "Lower"),
}

EVENT_PLACES = [
    "O’Neill Library lobby", "The Rat", "Reservoir", "Walsh lobby", "Mods", "Fulton 310",
    "Devlin 101", "Quad", "Heights Room",
]
PLACE_AREAS = {
    "O’Neill Library lobby": "Middle",
    "The Rat": "Lower",
    "Reservoir": "Off-campus",
    "Walsh lobby": "Lower",
    "Mods": "Lower",
    "Fulton 310": "Middle",
    "Devlin 101": "Middle",
    "Quad": "Middle",
    "Heights Room": "Middle",
}

AREAS = ["Upper", "Lower", "Middle", "Newton", "Off-campus"]
CLUB_CATEGORIES = ["Sports", "Arts", "Service", "Academic", "Social"]
LISTING_CATEGORIES = ["Furniture", "Textbooks", "Bikes", "Tickets", "Electronics", "Other"]

# Interests each club category matches, for suggestions.
CATEGORY_INTERESTS = {
    "Sports": ["Sports", "Running", "Intramurals", "Ski"],
    "Arts": ["Live music", "Photography", "Theatre"],
    "Service": ["Service"],
    "Academic": ["CS", "Data science", "Finance", "Pre-med", "Entrepreneurship"],
    "Social": [],
}

LISTING_CATEGORY_ART = {
    "Textbooks": ("g5", "book"),
    "Furniture": ("g2", "fridge"),
    "Bikes": ("g3", "bike"),
    "Tickets": ("g4", "ticket"),
    "Electronics": ("g6", "bag"),
    "Other": ("g6", "bag"),
}

# Create event: types and their fallback art (spec §11.5).
CREATE_EVENT_TYPES = ["Social", "Study", "Sports", "Meeting"]
EVENT_TYPE_ART = {
    "Social": ("g1", "spark"),
    "Music": ("g1", "music"),
    "Sports": ("g3", "ball"),
    "Academic": ("g2", "code"),
    "Service": ("g3", "users"),
    "Study": ("g5", "book"),
    "Meeting": ("g2", "users"),
}
# Filters use five types; Study and Meeting count as Academic.
FILTER_EVENT_TYPES = ["Social", "Music", "Sports", "Academic", "Service"]

REPORT_REASONS = ["Scam or fraud", "Harassment", "Inappropriate content", "Spam", "Something else"]

SAFETY_TIPS = [
    "Meet at a campus safe spot like the O’Neill Library lobby — busy and well lit.",
    "Keep the chat on Turma so there’s a record if something goes wrong.",
    "Never pay in advance or share payment details before you meet.",
    "Report anything that feels off. We review every report within 24 hours.",
]

COMMUNITY_GUIDELINES = [
    "Be respectful.",
    "No harassment or hate.",
    "No scams, and only meet at campus spots.",
    "No selling prohibited items.",
    "Report anything that feels off.",
]

TRENDING = [
    {"title": "Game Day tailgate", "count": "1.2k going", "href": "/events/e_tailgate"},
    {"title": "Involvement Fair", "count": "640 interested", "href": "/events/e_fair"},
    {"title": "Move-out freebies", "count": "88 listings", "href": "/market?moveout=1"},
]

SEASONAL_BANNERS = [
    {
        "key": "welcome", "active": True, "eyebrow": "Welcome Week",
        "line": "Involvement fair Saturday · Newton shuttle info · roommate mixers", "href": "/events/e_fair",
    },
    {
        "key": "gameday", "active": False, "eyebrow": "Game Day",
        "line": "Tailgate at the Mods · watch parties · rides", "href": "/events/e_tailgate",
    },
    {
        "key": "moveout", "active": False, "eyebrow": "Move-out",
        "line": "Free curb finds · bulk listings · storage tips", "href": "/market?moveout=1",
    },
]

# Events Map view pin positions per area.
AREA_PINS = {
    "Upper": ("30%", "25%"),
    "Middle": ("50%", "40%"),
    "Lower": ("45%", "65%"),
    "Newton": ("15%", "50%"),
    "Off-campus": ("75%", "30%"),
}

# Dev account picker (shown when no Google client ID is configured).
DEV_ACCOUNTS = [
    {"email": "jdoe27@bc.edu", "name": "Jordan D.", "label": "jdoe27@bc.edu — Jordan D."},
    {"email": "alex.m@gmail.com", "name": "Alex M.", "label": "alex.m@gmail.com — Alex M."},
    {"email": "new.student29@bc.edu", "name": "Casey N.", "label": "New BC student (new.student29@bc.edu)"},
]
