"""Content for the public landing page (/welcome) that isn't page copy: photo credits.

Every photo is from Wikimedia Commons under a free license that requires credit,
so the footer links to this list. Keep it in sync with static/img/landing/.
"""

PHOTO_CREDITS = [
    {
        "file": "gasson-dusk-wide.jpg",
        "subject": "Gasson Hall at dusk",
        "artist": "Jack Lewis",
        "license": "CC BY-SA 4.0",
        "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
        "source": "https://commons.wikimedia.org/wiki/File:Gasson_Hall,_2018_IMG_9859.jpg",
    },
    {
        "file": "devlin-hall.jpg",
        "subject": "Devlin Hall",
        "artist": "AntarcticanUS",
        "license": "CC BY-SA 4.0",
        "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
        "source": "https://commons.wikimedia.org/wiki/File:Devlin_Hall_Landscape.jpg",
    },
    {
        "file": "reservoir.jpg",
        "subject": "Chestnut Hill Reservoir",
        "artist": "Apextrancelike",
        "license": "CC0",
        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "source": "https://commons.wikimedia.org/wiki/File:Chestnut_Hill_Reservoir.jpg",
    },
    {
        "file": "oneill-tulips.jpg",
        "subject": "Spring on Main Campus",
        "artist": "Robert Gray",
        "license": "CC BY 2.0",
        "license_url": "https://creativecommons.org/licenses/by/2.0/",
        "source": "https://commons.wikimedia.org/wiki/File:Boston_College_Main_Campus_Flower_Beds_-_Spring_2020_19.jpg",
    },
    {
        "file": "newton-fall.jpg",
        "subject": "Newton Campus in the fall",
        "artist": "John Phelan",
        "license": "CC BY 3.0",
        "license_url": "https://creativecommons.org/licenses/by/3.0/",
        "source": "https://commons.wikimedia.org/wiki/File:Boston_College_Newton_Campus,_Newton_MA.jpg",
    },
    {
        "file": "bapst-labyrinth.jpg",
        "subject": "Memorial Labyrinth and Bapst Library",
        "artist": "Workman",
        "license": "CC BY-SA 4.0",
        "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
        "source": "https://commons.wikimedia.org/wiki/File:Boston_College_Memorial_Labyrinth_with_Bapst_Library_in_background.jpg",
    },
    {
        "file": "gasson-day.jpg",
        "subject": "Gasson Hall",
        "artist": "Amandajunyue",
        "license": "CC BY-SA 4.0",
        "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
        "source": "https://commons.wikimedia.org/wiki/File:Gasson_Hall_in_Boston_College.jpg",
    },
]

# Test accounts shown by the sign-in dialog until Google sign-in is connected (spec §3.1).
DEV_PICKER = [
    {"email": "jdoe27@bc.edu", "title": "Jordan D.", "initials": "JD", "color": "", "note": "Returning student"},
    {"email": "alex.m@gmail.com", "title": "Alex M.", "initials": "AM", "color": "c4", "note": "Not a bc.edu account"},
    {"email": "new.student29@bc.edu", "title": "New BC student", "initials": "NS", "color": "c2", "note": "First sign-in"},
]
