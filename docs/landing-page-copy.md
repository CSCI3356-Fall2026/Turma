# Turma Landing Page: Sections and Wording

> Branch: `landing-page-v1` · Route: `/welcome` (what every logged-out visitor sees)
> Goes with `landing-page-structure.md`. That file covers layout, states and Google auth; this one covers **what the page says**.

## Ground rules for the wording

- **Tone:** clear, warm and professional. Write like a well-run campus office, not an ad. Use short sentences and no slang, hype or exclamation marks.
- **Match the app:** reuse the approved phrases from the spec ("Find your BC in a minute.", "Your campus, all in one place.") so the landing page and the app sound like one product.
- **Typography:** no emoji. Use curly quotes and apostrophes (’ “ ”), the middle dot (·) as a separator, and an en dash (–) in ranges, as in the rest of Turma.
- **One main action:** every "Continue with your BC Google account" button does the same thing. Nothing competes with it.
- **Be honest:** only promise what the app actually does. Every claim below is true of the current build.
- **Not official BC:** Turma is a student project. The footer must say it isn't affiliated with Boston College, and the page must not use BC logos, seals or the official maroon-and-gold wordmark. The brand colors are fine; the trademarks are not.

---

## Section order

| # | Section | Purpose |
|---|---|---|
| 1 | Top bar | Brand + a way to sign in from anywhere |
| 2 | Hero | Say what Turma is and get the sign-in |
| 3 | Trust strip | Three reasons to believe it in five seconds |
| 4 | What you can do | The four parts of the app |
| 5 | How it works | Show that joining takes a minute |
| 6 | Safety and privacy | Answer "is this safe?" before it’s asked |
| 7 | For club officers | Speak to the people who bring their clubs |
| 8 | FAQ | Clear up the common doubts |
| 9 | Final call to action | One more chance to sign in |
| 10 | Footer | Links, contact and the disclaimer |

On mobile, every section stacks in this order. The spec’s sign-in card (hero) must stay first, so a student who already knows Turma can sign in without scrolling.

---

## 1. Top bar

- **Left:** the Turma logo (the maroon “t” tile with the gold dot) + **turma**
- **Right:** text button **Sign in** → scrolls to the hero button (or starts Google sign-in)

---

## 2. Hero

- **Chip:** Boston College students only
- **Headline:** Your campus, all in one place.
- **Subheadline:** Events, clubs, a student marketplace and the people you meet along the way — all in one place, and only for verified BC students.
- **Primary button:** Continue with your BC Google account
- **Helper line (shield icon):** Restricted to @bc.edu addresses. Signing in verifies you instantly — no code, no password, ever.
- **Legal line:** By continuing you agree to the Community Guidelines.

*Visual:* the maroon-to-gold gradient panel from the design (`.art.g1`). On desktop, the left brand panel carries the headline and the right panel holds the sign-in card.

---

## 3. Trust strip

Three short lines with icons, the same ones the onboarding brand panel uses:

| Icon | Line |
|---|---|
| shield | Every member is a verified BC student |
| ticket | Real RSVPs, real events |
| bag | Buy and sell with people you can trust |

---

## 4. What you can do

- **Section title:** Everything happening at BC, in one place
- **Intro:** Turma brings together the parts of campus life that are usually scattered across group chats, flyers and email lists.

| Card | Icon | Title | Text |
|---|---|---|---|
| 1 | ticket | Find something to do tonight | Browse what’s happening on campus this week, see which friends are going and RSVP in one tap. Your plans land on your calendar automatically. |
| 2 | users | Join clubs that fit you | Get suggestions based on your interests and major, follow clubs in one tap, and keep up with announcements and meetings without the inbox clutter. |
| 3 | bag | Buy and sell on campus | Textbooks, mini-fridges, bikes and game tickets from other BC students. Every sale meets at a well-lit campus spot. |
| 4 | chat | Connect with people you meet | Send a connection request, and message once they accept. Your inbox only has people you’ve chosen to talk to. |

---

## 5. How it works

- **Section title:** Set up in about a minute

| Step | Title | Text |
|---|---|---|
| 1 | Sign in with your BC Google account | No new password to remember. Google confirms you’re a BC student on the spot. |
| 2 | Add your class year and major | Two quick choices so Turma can show you what’s relevant. Interests are optional. |
| 3 | Follow clubs and RSVP | Pick a few clubs and events to start, and your Home fills up with what’s happening. |

---

## 6. Safety and privacy

- **Section title:** Built for trust from the first tap
- **Intro:** Turma is only as good as the people on it, so every feature starts with safety.

| Point | Text |
|---|---|
| Verified students only | Only accounts with a verified @bc.edu address can join. Everyone you see has a verified check next to their name. |
| Messages you choose | You can only message people you’ve connected with. No unsolicited messages from strangers. |
| Safe meetups | Every marketplace listing names a public campus meetup spot, like the O’Neill Library lobby. Your phone number stays private. |
| Your profile, your call | Choose who sees your bio, interests and major: everyone at BC or only your connections. |
| Report and block anywhere | Every profile, post, listing and message can be reported or blocked. Reports are reviewed within 24 hours. |

*Keep this claim accurate:* only say “reviewed within 24 hours” if someone on your team will actually check the report queue.

---

## 7. For club officers

- **Section title:** Run your club where your members already are
- **Text:** Post an event in under a minute, see who’s coming and export the RSVP list. Announcements are limited to one a week, so your members actually read them.
- **Small note:** New clubs are reviewed before they appear publicly.
- **Button (secondary style):** Start a club → begins sign-in, then goes to Create a club

---

## 8. FAQ

- **Section title:** Questions, answered

| Question | Answer |
|---|---|
| Who can join Turma? | Anyone with an active Boston College Google account (an @bc.edu address), including undergraduates and graduate students. |
| Is it free? | Yes. Turma is free for every BC student. |
| Why do I sign in with Google? | Because it’s the fastest way to confirm you’re a BC student. There’s no separate password, and Turma never sees your Google password. |
| What does Turma get from my Google account? | Your name, your BC email address and your profile photo. Nothing else. You can change or remove the photo anytime. |
| I tried to sign in and it didn’t work. | Make sure you choose your @bc.edu account in the Google window. Personal Gmail accounts can’t join. |
| Is Turma run by Boston College? | No. Turma is an independent student project and isn’t affiliated with or endorsed by Boston College. |
| How do I report something? | Use the Report option on any profile, post, listing or message. Our team reviews every report. |

---

## 9. Final call to action

- **Headline:** Find your BC in a minute.
- **Text:** See what’s happening at BC this week and who’s going.
- **Button:** Continue with your BC Google account

---

## 10. Footer

- **Links:** Community Guidelines · Safety tips · Contact
  - *Community Guidelines* opens the guidelines sheet (the 5 rules from the spec).
  - *Safety tips* opens the safety sheet that already exists in the app.
  - *Contact* is a `mailto:` link to your team’s email address.
- **Disclaimer:** Turma is an independent student project and is not affiliated with or endorsed by Boston College.
- **Copyright:** © 2026 Turma

Only add a Privacy Policy or Terms link if you actually write those pages. A dead link looks less professional than no link.

---

## The Community Guidelines sheet (already decided in the spec)

1. Be respectful.
2. No harassment or hate.
3. No scams, and only meet at campus spots.
4. No selling prohibited items.
5. Report anything that feels off.
