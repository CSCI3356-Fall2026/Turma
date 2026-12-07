"""Is this item allowed on the Turma Marketplace? Checked before a listing is saved (posting or
editing), so nothing inappropriate is ever stored or shown.

How it works, in plain terms:
1. Each RULE is one kind of item that isn't allowed (weapons, drugs, …), with the words that give it away.
2. The listing's text is normalized first, so simple tricks don't get through:
   capitals and accents ("WÉED" → "weed"), number-for-letter swaps ("w33d" → "weed"), and spaced-out
   letters ("w e e d", "w.e.e.d" → "weed").
3. Harmless phrases that contain a flagged word are removed before matching ("glue gun",
   "wine glasses", "weed whacker"), so normal dorm items aren't blocked.
4. Words match whole, with an optional plural ("gun" finds "guns" but not "begun").

It checks text, not photos: telling what's in a picture would need an image-recognition service.
To change what's blocked, edit RULES below. Tests: market/test_moderation.py.
"""

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    reason: str  # shown to the seller: "Weapons and ammunition aren’t allowed…"
    terms: tuple[str, ...]  # words or phrases that mean the item isn't allowed
    allow: tuple[str, ...] = ()  # harmless phrases that contain one of the terms


RULES: tuple[Rule, ...] = (
    Rule(
        "Weapons and ammunition",
        ("gun", "firearm", "rifle", "shotgun", "pistol", "handgun", "revolver", "glock", "ar15", "ar-15",
         "ammo", "ammunition", "taser", "stun gun", "brass knuckles", "switchblade", "butterfly knife",
         "machete", "crossbow", "explosives", "fireworks", "pepper spray gun"),
        allow=("nerf gun", "glue gun", "hot glue gun", "heat gun", "water gun", "squirt gun", "staple gun",
               "nail gun", "toy gun", "spray gun", "massage gun", "bubble gun", "rifle paper", "gun metal",
               "gunmetal", "top gun"),
    ),
    Rule(
        "Drugs, drug gear and prescription medicine",
        ("weed", "marijuana", "cannabis", "thc", "edibles", "cocaine", "mdma", "ecstasy", "lsd", "shrooms",
         "psilocybin", "ketamine", "heroin", "fentanyl", "meth", "adderall", "xanax", "oxycodone", "oxycontin",
         "percocet", "vicodin", "codeine", "bong", "dab pen", "dab rig", "prescription pills",
         "prescription meds", "prescription medication"),
        allow=("weed whacker", "weed eater", "weed killer", "weed trimmer", "weed puller"),
    ),
    Rule(
        "Alcohol, tobacco and vapes",
        ("alcohol", "beer", "vodka", "whiskey", "whisky", "tequila", "rum", "gin", "liquor", "booze", "wine",
         "hard seltzer", "white claw", "juul", "vape", "e-cig", "nicotine", "zyn", "cigarette", "cigar",
         "hookah"),
        allow=("root beer", "ginger beer", "beer pong", "wine glass", "wine glasses", "wine rack", "wine opener",
               "wine stopper", "wine red", "wine colored", "wine-colored", "rubbing alcohol", "alcohol wipes",
               "alcohol-free", "alcohol free", "gin rummy", "nicotine-free", "nicotine free"),
    ),
    Rule(
        "Fake IDs and counterfeit goods",
        ("fake id", "fake license", "fake driver's license", "counterfeit", "knockoff", "knock-off",
         "fake designer"),
    ),
    Rule(
        "Exam answers and paid schoolwork",
        ("exam answers", "test answers", "quiz answers", "midterm answers", "final answers", "test bank",
         "testbank", "write your essay", "write your paper", "do your homework", "take your exam",
         "take your test", "take your class"),
    ),
    Rule(
        "Adult content and services",
        ("porn", "porno", "pornography", "onlyfans", "sex toy", "dildo", "escort", "nudes", "xxx"),
    ),
    Rule(
        "Stolen items",
        ("stolen",),
    ),
    Rule(
        "Offensive language",
        ("fuck", "fucking", "shit", "bitch", "cunt", "slut", "whore"),
    ),
)

# Number-for-letter swaps ("w33d", "0xy", "$hrooms").
LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})


@dataclass(frozen=True)
class Problem:
    field: str  # the form field it was found in: title, description or price_suffix
    reason: str  # the rule's reason
    word: str  # the word that matched, as the seller typed it (roughly)

    @property
    def message(self) -> str:
        return (f"{self.reason} aren’t allowed on the Turma Marketplace (found “{self.word}”). "
                "Edit your listing to remove it.")


def _plain(text: str) -> str:
    """Lowercase, accents removed, and spaced-out letters joined ("W.E.E.D" → "weed")."""
    text = unicodedata.normalize("NFKD", text).lower()
    text = "".join(c for c in text if not unicodedata.combining(c))
    # Three or more single letters split by spaces, dots, dashes or underscores become one word.
    return re.sub(r"\b(?:[a-z0-9$@!][\s._\-*]+){2,}[a-z0-9$@!]\b",
                  lambda m: re.sub(r"[\s._\-*]+", "", m.group(0)), text)


def _pattern(term: str) -> re.Pattern:
    """A whole-word pattern for a term: words may be split by spaces or dashes, and the last word may
    be plural ("fake id" finds "Fake-IDs")."""
    words = [re.escape(w) for w in re.split(r"[\s\-]+", term)]
    body = r"[\s\-_.]*".join(words)
    return re.compile(rf"(?<![a-z0-9]){body}(?:s|es)?(?![a-z0-9])")


# Compiled once: (rule, [(term, pattern)], [allow pattern])
_COMPILED = [
    (rule, [(t, _pattern(t)) for t in rule.terms], [_pattern(a) for a in rule.allow])
    for rule in RULES
]


def _find(text: str) -> tuple[Rule, str] | None:
    plain = _plain(text)
    for variant in dict.fromkeys((plain, plain.translate(LEET))):  # as typed, then with swaps undone
        for rule, terms, allowed in _COMPILED:
            cleaned = variant
            for a in allowed:
                cleaned = a.sub(" ", cleaned)
            for term, pat in terms:
                m = pat.search(cleaned)
                if m:
                    return rule, m.group(0).strip()
    return None


def check(fields: dict) -> Problem | None:
    """The first problem in a listing's text, or None if it's allowed. `fields` has title,
    description and (optionally) price_suffix, as the seller typed them."""
    for field in ("title", "description", "price_suffix"):
        text = str(fields.get(field) or "")
        if not text:
            continue
        hit = _find(text)
        if hit:
            rule, word = hit
            return Problem(field, rule.reason, word)
    return None


def not_allowed() -> list[str]:
    """What can't be sold, for the listing form's "What can't I sell?" note."""
    return [r.reason for r in RULES]
