# Turma Landing Page: Structure Plan

> Branch: `landing-page-v1` · Scope: the sign-in landing page and the Google auth that sits behind it.
> Source of truth: `BUILD-SPEC.md` §3.1, §6, §8.1, §10 (flow 0), §11.1 and §14, plus the `01-onboarding.html` mockup.
> This is a plan only. There's no code here yet.

---

## 1. What the "landing page" is in Turma

Turma has no separate marketing page. The landing page is the **sign-in screen at `/welcome`**. It's the first thing every logged-out visitor sees. Every app route sends logged-out users here (the route guard in §6 of the spec).

It belongs to two pages and one pop-up:

| Piece | Route | When you see it |
|---|---|---|
| **Landing / sign-in** | `/welcome` | Any logged-out visit |
| **Blocked page** | `/welcome/blocked` | You signed in with a Google account that isn't `@bc.edu` |
| **Community Guidelines sheet** | (pop-up on `/welcome`) | You click "Community Guidelines" |

Where it fits in the whole app (Flow 0, "Account"):

```
Visitor ──▶ /welcome ──[Continue with Google]──▶ Google popup
                                                   │
                     ┌─────────────────────────────┼──────────────────────────┐
                     ▼                             ▼                          ▼
           not @bc.edu                   @bc.edu, NEW user           @bc.edu, RETURNING user
        /welcome/blocked          /onboarding/year-major (step 2)     Home "/" (or the page
        (nothing is saved)        → interests → clubs → people → /     they were trying to open)
```

The landing page is **step 1 of 5** in onboarding. Steps 2 to 5 belong to the rest of the team (or come later). Your job ends once the user is verified and sent to the right place.

---

## 2. Layout: what goes where

The page has **3 layouts**, one per screen size (spec §3.2):

| Screen width | Layout |
|---|---|
| under 768px | **Mobile:** stacked, hero on top, actions below |
| 768 to 1000px | **Tablet:** one centered card (max 520 wide), with the brand panel as a 200px banner on top |
| over 1000px | **Desktop:** two columns, brand panel on the left (260px) and action panel on the right |

None of the three has a nav bar, sidebar, tab bar or message dock. The landing page stands alone.

### 2a. Mobile (under 768px)

```
┌──────────────────────────────────┐
│ ░░░░░░░░ HERO (280px tall) ░░░░░░│  ← maroon/gold gradient block (.art.g1)
│ ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░│
│ ░░                             ░░│
│ ░░ [Boston College students only]│  ← frosted "glass" chip
│ ░░ Find your BC                ░░│  ← white headline, 32px
│ ░░ in a minute.                ░░│
├──────────────────────────────────┤
│                                  │
│ ┌──────────────────────────────┐ │
│ │ G  Continue with your BC     │ │  ← THE button (full width)
│ │    Google account            │ │
│ └──────────────────────────────┘ │
│                                  │
│ 🛡 Restricted to @bc.edu addresses.│  ← small muted helper line + shield icon
│   Signing in verifies you        │
│   instantly — no code, no        │
│   password, ever.                │
│                                  │
│  By continuing you agree to the  │  ← small centered line; "Community
│      Community Guidelines        │     Guidelines" is a clickable link
└──────────────────────────────────┘
```

Top to bottom: **hero → button → helper line → guidelines line.** The body fills the full screen height. The hero sits at the top and the actions at the bottom (`justify-content: space-between`).

### 2b. Desktop (over 1000px)

```
┌────────────────────┬──────────────────────────────────────────────┐
│░░░ BRAND PANEL ░░░░│                                              │
│░░░ (260px wide) ░░░│        ACTION PANEL (white, padding 56/64)   │
│░░░░░░░░░░░░░░░░░░░░│                                              │
│░░░░░░░░░░░░░░░░░░░░│   Find your BC in a minute.      ← h1, 30px  │
│░░░░░░░░░░░░░░░░░░░░│                                              │
│░[BC students only]░│   ┌────────────────────────────────────┐     │
│░ Your campus,     ░│   │ G  Continue with your BC Google    │     │
│░ all in one       ░│   │    account                         │     │
│░ place.   (44px)  ░│   └────────────────────────────────────┘     │
│░                  ░│                                              │
│░ 🛡 Every member is a│   🛡 Restricted to @bc.edu addresses…        │
│░   verified BC     ░│                                              │
│░   student         ░│   By continuing you agree to the             │
│░ 🎟 Real RSVPs,     ░│   Community Guidelines                       │
│░   real events     ░│                                              │
│░ 👜 Buy and sell    ░│                                              │
│░   with people you ░│                                              │
│░   can trust       ░│                                              │
└────────────────────┴──────────────────────────────────────────────┘
         min-height 560px · no progress bar on step 1
```

The **left brand panel stays the same on every onboarding step.** Only the right panel changes. So build the brand panel as its own reusable piece. The teammates doing steps 2 to 5 will reuse it.

(The icons in these sketches only show where things go. The real UI uses the SVG icon set from Appendix B and never uses emoji. That's spec rule 3.)

### 2c. Tablet (768 to 1000px)

```
┌───────────────────────────────┐
│░░ brand panel as 200px banner░│
├───────────────────────────────┤
│  Find your BC in a minute.    │
│  [ G  Continue with Google ]  │
│  🛡 helper line               │
│  guidelines line              │
└───────────────────────────────┘
   one centered card, max-width 520
```

---

## 3. Inventory: how many of each thing

### Pictures and images

| Item | Count | Notes |
|---|---|---|
| Photos | **0** | No photo files on this page |
| Hero / brand graphic | **1** | A CSS gradient block (`.art.g1`) in BC maroon and gold. It's styling, not an image file. Mobile shows it as the top hero; desktop shows it as the left panel |
| Logo | 0 | The mockup shows no logo on this screen |

### Buttons and links

| Item | Count | What it does |
|---|---|---|
| **"Continue with your BC Google account"** (`.btn.google.block`) | **1** | The page's only main action. It starts Google sign-in |
| **"Community Guidelines"** text link | **1** | Opens the guidelines sheet |
| "Close" (inside the sheet) | 1 | Closes the sheet |

The design rule is **one primary action per screen.** The Google button is the only big button, and nothing should compete with it.

### Icons

| Where | Icons |
|---|---|
| Mobile and right panel | `google` (in the button), `shield` (helper line) |
| Desktop brand panel | `shield`, `ticket`, `bag` (one per trust line) |
| Success toast | `check` |
| Error banner | `x` |

### Text pieces (exact wording from the spec)

| Piece | Mobile | Desktop |
|---|---|---|
| Chip | "Boston College students only" | same |
| Headline | "Find your BC / in a minute." (32px, white, on the hero) | Brand panel: "Your campus, / all in one place." (44px). Right panel: "Find your BC in a minute." (30px) |
| Trust lines | none | "Every member is a verified BC student" · "Real RSVPs, real events" · "Buy and sell with people you can trust" |
| Helper | "Restricted to @bc.edu addresses. Signing in verifies you instantly — no code, no password, ever." | same |
| Legal line | "By continuing you agree to the Community Guidelines" | same |

The spec wants curly apostrophes (’), the em dash (—) and the exact strings above (spec rule 2).

---

## 4. Every state the page can be in

You'll need to show and explain each of these when you present.

| # | State | What the user sees | Trigger |
|---|---|---|---|
| 1 | **Default** | The layout above | Page load |
| 2 | **Loading** | Google button disabled and marked busy (`aria-busy`) | Google popup is open or the sign-in is being checked |
| 3 | **Success, new user** | Toast "Verified jdoe27@bc.edu", then redirect to `/onboarding/year-major` | `@bc.edu` + verified email + no class year or major yet |
| 4 | **Success, returning user** | Toast, then redirect to `/` (or the page they first tried to open) | `@bc.edu` + profile already complete |
| 5 | **Popup closed** | Nothing changes and no message appears | User closed the Google popup |
| 6 | **Network / Google error** | Red error banner **above** the button: "Couldn’t reach Google. Check your connection and try again." | Google script failed or network down |
| 7 | **Blocked** | Goes to `/welcome/blocked` (section 5) | Email isn't `@bc.edu` or isn't verified |
| 8 | **Guidelines open** | A bottom sheet (mobile) or modal (desktop) with 5 bullets | Clicked "Community Guidelines" |

Already signed in and visiting `/welcome`? Redirect straight to `/`.

---

## 5. The blocked page (`/welcome/blocked`)

It uses the same layout as the landing page with three changes:

```
┌──────────────────────────────────┐
│ ░░░ HERO (200px, shorter) ░░░░░░ │
│ ░░ Find your BC in a minute. 28px│
├──────────────────────────────────┤
│ ┌ ✕ ─────────────────────────────┐│  ← red error banner (.state.err)
│ │ That Google account isn’t a   ││
│ │ bc.edu address. You signed in ││
│ │ as alex.m@gmail.com. Try again││
│ │ with your BC account.         ││
│ └────────────────────────────────┘│
│ [ G  Try a different Google account ]│ ← forces Google's account chooser
│ 🛡 Turma only opens for @bc.edu   │
│   accounts. There’s no other way │
│   to sign up.                    │
└──────────────────────────────────┘
```

- **1 button:** "Try a different Google account".
- The email is passed in **router state, not the URL.** Personal data must never go in a URL.
- If someone opens `/welcome/blocked` directly with no email in state, redirect them to `/welcome`.
- **Nothing is saved** for a non-BC account.

---

## 6. Community Guidelines sheet

It's a small pop-up with a title, **5 short bullets** and a Close button:

1. Be respectful.
2. No harassment or hate.
3. No scams. Only meet at campus spots.
4. No selling prohibited items.
5. Report anything that feels off.

---

## 7. Component breakdown (how to split it up before coding)

These are just names for now. You'll build them later. Think of the page as Lego bricks:

```
WelcomePage  (/welcome)
├── OnboardingLayout          ← picks the mobile, tablet or desktop arrangement
│   ├── BrandPanel            ← gradient + chip + headline (+ trust lines on desktop)
│   │                            REUSED by onboarding steps 2–5 and the blocked page
│   └── (right side / lower half)
│       ├── Headline          ← "Find your BC in a minute." (desktop only, in panel)
│       ├── ErrorBanner       ← only shown in state 6
│       ├── GoogleButton      ← the one primary action
│       ├── HelperLine        ← shield + "Restricted to @bc.edu…"
│       └── GuidelinesLine    ← text + link that opens ↓
├── GuidelinesSheet           ← pop-up with 5 bullets
└── Toast                     ← "Verified {email}"

BlockedPage  (/welcome/blocked)
└── same OnboardingLayout + BrandPanel, with ErrorBanner + GoogleButton ("Try a different…")
```

Suggested folders (spec §3.1: React + TypeScript + Vite):

```
src/
├── pages/welcome/        WelcomePage, BlockedPage
├── components/onboarding/ BrandPanel, OnboardingLayout, GuidelinesSheet
├── components/ui/        GoogleButton, Toast, ErrorBanner (shared app-wide)
├── auth/                 ← YOUR Google auth part (section 8)
└── styles/turma.css      ← Appendix A of the spec, copied word for word
```

**Note:** the `Turma` repo currently has only a LICENSE and `.gitignore`. Someone on the team has to set up the Vite project first. Agree with your team on who does that.

---

## 8. Google auth: what you need to learn, in order

The landing page is mostly layout. **The auth is the hard part.** Here's the learning path, concept by concept.

### 8.1 The big picture

```
 Your page                    Google                         Your app
 ─────────                    ──────                         ────────
 1. loads Google's script ──▶
 2. user clicks button   ──▶  3. Google shows its own popup
                              4. user picks an account
                         ◀──  5. Google hands back an "ID token"
                                 (a signed JWT with the user's
                                  name, email, photo, hd, etc.)
 6. read + CHECK the token ────────────────────────────────▶ 7. allowed? → onboarding / Home
                                                               not allowed? → /welcome/blocked
```

You never see or handle the user's Google password. Google does the login, and your app only checks the result. That's the selling point for your presentation.

### 8.2 Concepts to learn (in this order)

| # | Concept | What to understand | Spec link |
|---|---|---|---|
| 1 | **OAuth 2.0 vs OpenID Connect (OIDC)** | OAuth means "let this app access X". OIDC means "tell this app who I am". Sign-in uses OIDC | §1 |
| 2 | **Google Cloud Console setup** | Create a project, set up the OAuth consent screen, then create an **OAuth Client ID** (type: Web application). Add `http://localhost:5173` as an Authorized JavaScript origin | §3.1 |
| 3 | **Client ID and env variables** | Put the ID in `.env` as `VITE_GOOGLE_CLIENT_ID`. **Never commit `.env`**, so check it's in `.gitignore` | §3.1 |
| 4 | **Google Identity Services (GIS)** | Google's browser library (`accounts.google.com/gsi/client`). Learn how it renders the button or popup and returns a credential | §3.1 |
| 5 | **The ID token (a JWT)** | Three parts (header.payload.signature). Decode the payload and look at the `email`, `email_verified`, `hd`, `name` and `picture` claims | §3.1 |
| 6 | **The `hd: "bc.edu"` hint** | It tells Google to *prefer* bc.edu accounts in the chooser. It's only a hint and doesn't block anyone, which is why step 7 exists | §3.1 |
| 7 | **The three checks** | Allow the user in only if **all** pass: `email` ends with `@bc.edu` **and** `email_verified === true` **and** `hd === "bc.edu"`. Anything else goes to blocked | §3.1, §8.1 |
| 8 | **Auth state (React Context)** | Somewhere app-wide that stores "who's signed in", so every page can read it | §3.1 `src/auth/` |
| 9 | **Route guards** | Logged out → `/welcome` (remember where they were going). Logged in but no year or major → onboarding. Logged in and complete → `/welcome` redirects to `/` | §6 |
| 10 | **Dev account picker** | When `VITE_GOOGLE_CLIENT_ID` **isn't** set, show a fake picker with 3 test accounts: `jdoe27@bc.edu` (returning), `alex.m@gmail.com` (blocked) and `new.student29@bc.edu` (new user). That lets you demo all 3 paths without Google | §3.1 |
| 11 | **Sign out** | Clear auth state and return to `/welcome`. It lives in Settings | §14 |

### 8.3 A security point worth presenting

Checking the token **in the browser** is fine for this class build because the spec uses a mock backend. In a real production app, the browser can be tampered with. So the **server** must re-verify the ID token: check Google's signature, that `aud` matches your client ID, that `iss` is Google, and that it hasn't expired. Only then should the server trust the email. Saying this in your presentation shows you understand *why* and not just *how*.

### 8.4 The `src/auth/` folder (plan only)

| File | Job |
|---|---|
| `AuthProvider` | Holds the signed-in user and exposes `signIn()` and `signOut()` to the whole app |
| `google` | Talks to Google Identity Services: loads the script, opens the popup, gets the token |
| `verify` | The 3 checks from 8.2 #7. Returns "allowed" or "blocked" |
| `devPicker` | The fake account sheet used when there's no client ID |
| `RequireAuth` / guards | The redirect rules from 8.2 #9 |

---

## 9. Suggested build order (when you start coding)

1. Set up the Vite + React + TS project and copy Appendix A into `turma.css`.
2. Build the **static** `/welcome` page for mobile (no auth, button does nothing).
3. Add the desktop and tablet layouts, and pull out `BrandPanel`.
4. Add the Guidelines sheet and the Toast.
5. Build the **dev picker** and auth context so all 3 paths work with fake accounts.
6. Build `/welcome/blocked`.
7. Add the route guards.
8. Create the Google Cloud Client ID and swap in **real** Google sign-in.
9. Test the states from section 4 one by one.

Steps 1 to 7 need no Google account setup at all, so you can make progress before getting the Client ID working.

---

## 10. Presentation cheat sheet

- **What:** the single entry point to Turma. One button, BC students only.
- **Why one button:** Google already verifies the email, so there's no password, no email code and no signup form. Less friction and stronger trust.
- **How we keep non-BC people out:** three checks on Google's ID token (`@bc.edu`, `email_verified`, `hd`). Failures go to a blocked page and **nothing is stored**.
- **Responsive:** 3 layouts (mobile stacked, tablet card, desktop split). The brand panel is reused across all onboarding steps.
- **States handled:** default, loading, success (new or returning), popup closed, network error and blocked.
- **Privacy:** the email moves in router state, never the URL. No data is kept for rejected accounts.
- **Production note:** a real deployment re-verifies the token on the server.
