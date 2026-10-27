"""Seed configuration lists (spec §9.9) and other fixed copy."""

from core.interests import INTERESTS  # noqa: F401  (the vocabulary lives in core/interests.py)

# Interest chips used by Home filters and the New post form.
FILTER_INTERESTS = ["Running", "Music", "Coding", "Volunteering", "Sports"]

# Programs students can pick (BC undergraduate majors and minors across MCAS, Carroll, Lynch and Connell).
# Alphabetical, no B.A./B.S. split, and near-identical programs are grouped (for example one "Accounting").
# "Undeclared" is not a program but is a real state, so it stays as a major. Students search these lists.
MAJORS = [
    "Accounting", "African and African Diaspora Studies", "American Heritages",
    "Applied Physics", "Applied Psychology and Human Development", "Art History",
    "Biochemistry", "Biology", "Business Analytics",
    "Chemistry", "Classical Studies", "Communication",
    "Computer Science", "Economics", "Elementary Education",
    "English", "Entrepreneurship", "Environmental Geoscience",
    "Environmental Studies", "Film Studies", "Finance",
    "French", "General Management", "Geological Sciences",
    "German Studies", "Global Public Health and the Common Good", "Hispanic Studies",
    "History", "Human-Centered Engineering", "Independent",
    "International Studies", "Islamic Civilization and Societies", "Italian",
    "Linguistics", "Management and Leadership", "Marketing",
    "Mathematics", "Mathematics/Computer Science", "Music",
    "Neuroscience", "Nursing", "Perspectives on Spanish America",
    "Philosophy", "Physics", "Political Science",
    "Psychology", "Russian", "Secondary Education",
    "Slavic Studies", "Sociology", "Studio Art",
    "Theatre", "Theology", "Transformative Educational Studies",
    "Undeclared",
]

MINORS = [
    "Accounting", "African and African Diaspora Studies", "American Studies",
    "Ancient Civilization", "Ancient Greek", "Applied Psychology and Human Development",
    "Arabic", "Art History", "Asian Studies",
    "Biology", "Catholic Studies", "Chemistry",
    "Chinese", "Communication", "Computer Science",
    "Cyberstrategy and Design", "Dance", "Data Science",
    "Design Thinking and Innovation", "East European and Eurasian Studies", "Economics",
    "Educational Theatre", "English", "Environmental Studies",
    "Faith, Peace & Justice", "Film Studies", "Finance",
    "Foundation in Education", "French", "Geological Sciences",
    "German", "German Studies", "Global Public Health and the Common Good",
    "Hispanic Studies", "History", "Immigration, Education, and Humanitarian Studies",
    "Inclusive Education", "International Studies", "Irish Studies",
    "Islamic Civilization and Societies", "Italian", "Jewish Studies",
    "Journalism", "Latin American Studies", "Leadership in Higher Education and Community Settings",
    "Linguistics", "Management and Leadership", "Managing for Social Impact and the Public Good",
    "Marketing", "Mathematics", "Medical Humanities, Health, and Culture",
    "Middle School Mathematics Teaching", "Music", "Philosophy",
    "Physics", "Religion and American Public Life", "Research, Evaluation, and Measurement",
    "Restorative and Transformational Justice", "Russian", "Secondary Education",
    "Sociology", "Special Education", "Studio Art",
    "TELL Certificate", "Theatre", "Theology",
    "Women's & Gender Studies",
]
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
    "Sports": ["Sports", "Running", "Intramurals", "Outdoors", "Fitness"],
    "Arts": ["Music", "Photography", "Theater", "Art", "Dance"],
    "Service": ["Volunteering", "Social Justice"],
    "Academic": ["Coding", "AI", "Finance", "Medicine", "Entrepreneurship", "Research"],
    "Social": ["Social Events", "Parties"],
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

