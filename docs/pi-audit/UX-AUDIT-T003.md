# T-003: UI/UX audit of the pi app (read-only)

Date 2026-12-07. Code: `origin/main` `bcc3ca82`, production build, run in system Chrome.
Method: `apps/pi/tests/ux-audit.spec.ts` visits 35 routes at 390 px and 1280 px (70 page loads),
records layout, accessibility and console facts, and saves screenshots. It never fails; it reports.

## Evidence limits (read first)
- **API is the network mock** from `tests/support.ts`. Only home, inbox and one conversation have
  data. Every other signed-in route showed its **error state** ("We couldn't find that. Try again").
  So this audit covers layout, navigation, error handling and accessibility. It does **not** cover
  screens filled with real data, real-time behaviour, or the pi Customer portal beyond its error state.
- Console "404" lines come from the mock (unmocked endpoints), not from the product.
- Not done: keyboard-only walk, colour-contrast measurement, screen-reader pass, Lighthouse.

## Verified
| Check | Result |
|---|---|
| Horizontal overflow, 70 loads | none |
| Public pages (landing, sign-in, sign-up, forgot-password) | one `h1`, a `main`, titles set |
| Signed-in routes | page titles set on all; `lang` set |
| Mobile shell (390 px) | bottom tab bar, workspace switcher, notifications, floating assistant; conversation view keeps Approve / Edit / Discard in reach |
| Error state | plain wording, a Try again button, no blank screen |
| Real-time | not assessable here (mock only) |

## Findings
| ID | Severity | Finding | Evidence | Suggested fix |
|---|---|---|---|---|
| UX-1 | low | "Resend email" and "Dismiss" in the unverified-email banner are under the WCAG 2.2 AA minimum target size (24 px) at 390 px; the same on "See all" on home and the auth-page footer links | sweep `smallCount` 3-6 per page at 390 px | give inline links `min-height: 24px` with padding |
| UX-2 | low | `/my-pi`, `/team`, `/setup` and `/customer` have **no `h1`** in their error state (other routes have one) | sweep `h1=0` | render the page heading outside the data branch, or an `h1` in the error component |
| UX-3 | low | The file input on `/my-pi/knowledge` has no accessible name | sweep `unnamed=1` | `aria-label` on the input |
| UX-4 | info | "Skip to content" is a visually hidden link (counted as small); expected | | none |
| UX-5 | unknown | Data-filled screens, contrast, keyboard path and real-time updates are **not verified** | evidence limits above | rerun the sweep against the API on the disposable DB with seeded data |

No high or medium defect was found within these limits. This audit does not support a redesign;
the findings are small fixes. The sweep should be rerun against a seeded API before Phase 6 scope
is decided.

## Rerun
`cd apps/pi && npm ci && npm run build && npx playwright test tests/ux-audit.spec.ts`
(needs Playwright's Chromium, or a config with `channel: "chrome"`; set `UX_AUDIT_OUT` for the output folder).
