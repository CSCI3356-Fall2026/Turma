"""Profile choices, feed interests and shared safety copy."""

from core.interests import INTERESTS  # re-export for account forms


FILTER_INTERESTS = ["Running", "Music", "Coding", "Volunteering", "Sports"]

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

CATEGORY_INTERESTS = {
    "Sports": ["Sports", "Running", "Intramurals", "Outdoors", "Fitness"],
    "Arts": ["Music", "Photography", "Theater", "Art", "Dance"],
    "Service": ["Volunteering", "Social Justice"],
    "Academic": ["Coding", "AI", "Finance", "Medicine", "Entrepreneurship", "Research"],
    "Social": ["Social Events", "Parties"],
}

# Campus safe meetup spots (spec §9 rule 10). Every marketplace listing must name one; the first is the default.
CAMPUS_SPOTS = [
    "O’Neill Library lobby",
    "Walsh lobby",
    "Lower lobby (Corcoran Commons)",
    "Mods gate",
    "Fulton Hall lobby",
    "Stokes lobby",
    "Newton Campus Trinity Chapel lot",
    "The Rat",
]
# Residence hall lobbies also count as safe spots (staffed front desks, busy, well lit).
DORM_LOBBIES = [f"{hall} lobby" for hall in [
    "2150 Commonwealth Ave", "66 Commonwealth Ave", "90 St. Thomas More", "Cheverus Hall", "Claver Hall",
    "Cushing Hall", "Duchesne Hall", "Edmonds Hall", "Fenwick Hall", "Fitzpatrick Hall", "Gabelli Hall",
    "Gonzaga Hall", "Greycliff Hall", "Hardey Hall", "Ignacio Hall", "Keyes Hall", "Kostka Hall", "Loyola Hall",
    "Medeiros Hall", "Roncalli Hall", "Rubenstein Hall", "Shaw House", "Stayer Hall", "Vanderslice Hall",
    "Voute Hall", "Welch Hall", "Williams Hall", "Xavier Hall",
]]
SAFE_SPOTS = CAMPUS_SPOTS + DORM_LOBBIES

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
