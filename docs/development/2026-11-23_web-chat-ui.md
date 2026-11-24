# Web chat UI refresh

**Date:** 2026-11-23
**Branch:** `feature/web-chat-ui`
**PRP:** `PRPs/netbox-web-chat-ui.md` (brief with the review: `PRPs/initials/netbox-web-chat-ui.md`)

Frontend-only rework of the Nuxt chat UI. Nothing under `src/` changed and the wire protocol is
untouched.

## Why

A browser review the same day found two broken responsive states and a layout that did not
scale:

- At 390 px the drawer's dimming overlay covered the drawer itself, so every tap inside closed
  it. The overlay was a child of the transformed `<aside>`, and a transformed element is the
  containing block for `position: fixed` descendants.
- At exactly 768 px the sidebar was off-canvas and the menu button hidden: a raw
  `max-width: 768px` query and Tailwind's `md:` (`min-width: 768px`) both matched.
- Phone: 114 px header + 185 px composer left 545 of 844 px for the transcript.
- 1920 px: text lines 1,528 px wide.
- Sidebar: flat list, no search, titles cut at about 17 characters, rename/delete on hover only.

## What changed

- **Shell.** One 56 px header row; transcript and composer in a centred 50rem column;
  `100dvh`, safe-area insets; one breakpoint (`lg`, 1024 px) through `lg:` / `max-lg:` only.
- **Sidebar.** Collapsible at `lg` and up (state on `<html data-sidebar>` so reload does not
  flash), modal drawer below with a focus trap. Search, recency groups, pinning, a row menu
  (Rename, Pin, Export as Markdown, Delete), delete with a 5 s Undo before the server
  `DELETE`, a Usage panel holding the token ledger and "Clear all".
- **Accordions.** One `Disclosure.vue` replaces the four hand-rolled toggles. Tool calls and
  the stats footer merged into one collapsed line above each answer (`TurnActivity.vue`).
  Long tables (> 15 rows) and code blocks (> 25 lines) start clamped.
- **Turn feedback.** Live progress line from chunks already on the wire; sticky-bottom
  scrolling that releases on wheel/touch/keys, with "Jump to latest".
- **Composer.** Autosize, send/stop inside the field, per-conversation drafts, IME guard,
  Enter is a newline on touch keyboards.
- **Theme.** Tailwind `darkMode: 'class'`, light / dark / system toggle, inline head script so
  the stored theme applies before first paint. Code blocks follow the theme.
- **Dependencies.** `@vueuse/core`, `@vueuse/integrations`, `focus-trap`. Icons are inline SVG.

## Fixes that were not layout

- `---` and `~~strike~~` were stripped by the sanitizer allow-list; links opened in the same tab.
- Multi-line user messages collapsed onto one line.
- Opening an old conversation bumped its `updatedAt` (it jumped to the top as "Just now").
  `updateConversation()` now treats only a changed transcript as activity. Renaming no longer
  bumps it either.
- Cancel always said "rolled back"; it now uses the server text and reports a failed rollback
  (`rolled_back_messages: -1`). The cancelled question is marked "not in the model's memory".
- A tool call still pending when a turn was cancelled stayed "running" forever; finished turns
  now show it as "no result".
- "Clear all" left the composer disabled and did not delete server threads.
- "New conversation" stacked empty rows; it now reuses an empty conversation.
- Removed Ctrl+Shift+Delete (wiped all conversations; also the browser's own shortcut) and
  Ctrl+N (never reaches the page). New conversation is Ctrl/Cmd+Shift+O.

## Departures from the PRP

- The packages were written in their final form in one pass, not as five separately mergeable
  stages. P0 was not checked on its own.
- `ChatInput`'s unused `editMode` props were removed with the rewrite (the PRP said to leave
  them). Edit-and-resend is still out of scope.
- Retry is offered only on failed or cancelled turns, as planned.
- A found-while-testing fix the PRP did not list: the drawer's `visibility` must not be
  transitioned on open. A transitioned value is still `hidden` on the first frame, and the
  focus trap cannot move focus into a hidden element.

## Verification

Baseline before any change: `nuxt build` passes, `nuxi typecheck` 0 errors,
`pytest tests/test_web_*.py` 45 passed.

After:

| Check | Result |
|---|---|
| `nuxt build` (scratch copy of `frontend/`) | pass |
| `nuxi typecheck` | 0 errors |
| `npm test` (pure utils, `node --test`) | 15 / 15 |
| `pytest tests/test_web_*.py` | 45 passed (unchanged) |

Browser (Playwright MCP, Chromium, seeded data plus two live turns on the local model):

| # | Check | Result |
|---|---|---|
| 1 | 390: hit-test on "New conversation" inside the open drawer | the button; overlay covers 390x844 |
| 2 | 390: tap a row / tap outside / Esc | selects and closes / closes / closes, focus back on the toggle |
| 3 | 768 and 1023: toggle visible, opens the drawer | pass |
| 4 | `hr`, `del`, `a[target=_blank]`, 3-line user message | pass |
| 5 | keyboard: focus a row, Enter; Tab to its menu, arrows, Enter | pass |
| 6 | no horizontal overflow at 390 / 768 / 1024 / 1440 | pass |
| 7 | 390x844 transcript share of the viewport | 0.80 (was 0.65; header 56 px, composer 114 px) |
| 8 | 1920: widest paragraph | 768 px (was 1,528) |
| 9 | theme toggle changes a scoped component, survives reload | pass (`html.dark`, sidebar `rgb(3, 7, 18)`) |
| 10 | Ctrl+B collapses, state survives reload | pass |
| 11 | every `[aria-expanded]` is a button with `aria-controls` | 27 of 27 (menu triggers use `aria-haspopup`) |
| 12 | seeded turn summary | `3 NetBox calls · 1 error · 1m 14s`, 3 steps + Usage |
| 13 | search "vlan" / no match / Esc | filtered with snippet / "No matches" / groups restored |
| 14 | delete + Undo, then delete + wait | row restored, 0 requests; then 1 `DELETE` |
| 15 | pin | under "Pinned" after reload |
| 16 | live turn "What sites do I have?" (29 s) | progress named the tool; activity closed when text began; scroll-up held while content grew 284 -> 469 px; Jump to latest returned to the bottom |
| 17 | Esc during a second live turn | server cancel text, question marked rolled back, Retry offered |
| 18 | connection dropped with text typed | text kept, composer disabled, chip "offline" |
| 19 | reduced motion | `document.getAnimations().length === 0` |

How the browser pass was run, and what that means for its reach:

- The dev server on :3010 had been running since 9 November and did not pick up the new
  `tailwind.config.ts`; it answered 500 until restarted. The pass ran against a second dev
  server on :3011 serving a copy of `frontend/`, with the backend's CORS headers rewritten by
  Playwright (the backend allows :3010 only).
- Row 18 dropped the WebSocket through Playwright. The backend was not stopped, so the path
  where `sendMessage()` itself fails on a half-open socket was not exercised.
- Rows ran in light and dark at 1440; the other widths were checked in light only.
- Not verified: real phones or tablets, iOS Safari with the on-screen keyboard, touch
  (`pointer: coarse`) styles, screen readers, Firefox and Safari.

## Follow-ups

- Check the keyboard-inset behaviour on an iPhone and an Android phone.
- The 15-row table clamp hides most of a "list all sites" answer behind one click; revisit the
  threshold after some real use.
- Edit-and-resend, a model picker and server-side transcript restore stay out of scope.

## Addendum, 24 November: status panel and the server's name

The status panel said `Backend: llamacpp` while the agent was running on Strata. `llamacpp`
is the `LLM_BACKEND` adapter, not the server product, so the panel was naming the wrong thing.

- **Backend (the one change under `src/` in this branch):** `llama_status.probe()` now keeps
  the `service` field from the model server's `/health` reply, and `GET /status` returns it as
  `server` (`null` when the server does not name itself, as with stock llama-server).
  `backend` is unchanged, so older clients are unaffected.
- **Panel:** shows `Server: Strata (llama.cpp API)`, falling back to the adapter's label when
  `server` is absent (`frontend/utils/serverLabel.ts`).
- **Layout:** the flat six-row list became a live-state line, a Model group and a Context
  group. Label and value sit side by side with values on one left edge, and stack when the
  panel itself is under 16rem wide (a container query, not a viewport one). The help text is
  behind a "What is this?" disclosure.
- **Below 640px the panel is a bottom sheet** (modal dialog, focus trap, close button,
  backdrop). The popover was anchored to the chip and hung 28px off the left edge at 320px.

Checked: 49 backend web tests (4 new for the probe), 17 frontend unit tests, type-check and
build; the panel in Chromium at 320, 390, 768 and 1440px, light and dark at 1440. The Strata
label was checked in the browser with a stubbed `/status`, because the running web backend
predates this change.
