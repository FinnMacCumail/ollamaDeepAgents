name: "NetBox Web Chat UI refresh (responsive shell, accordions, sidebar, snappier feel)"
description: |
  Frontend-only refresh of the Nuxt chat UI in `frontend/`: fix the broken phone drawer and the
  768 px gap, give the app a centred reading column and a one-row header, replace the four
  hand-rolled toggles with one accessible disclosure component, rebuild the conversations
  sidebar (search, date groups, pinning, row menu, undo delete), and make long turns easier to
  follow (live progress line, sticky-bottom scrolling). Nothing under `src/` changes. Follows
  PRPs/netbox-web-chat.md in shape. Brief: PRPs/initials/netbox-web-chat-ui.md.

## Purpose
The chat works but reads like a debugging console. A browser review on 2026-11-23 found two
responsive states that are simply broken, a sidebar that stops scaling after a dozen
conversations, and a transcript that puts diagnostics on the same level as the answer. This PRP
fixes the defects first, then restructures the shell, then layers the accordions, sidebar and
polish on top, so each package leaves a working app.

## Core Principles
1. **Context is King**: every file:line below was read on 2026-11-23 at commit `842a36d`; every measurement came from Playwright against the running dev server.
2. **Validation Loops**: build + pure-function tests with `node --test`, then a Playwright MCP pass at four widths in both themes.
3. **Information Dense**: class names, refs, storage keys and chunk fields are the real ones.
4. **Progressive Success**: P0 (defects) -> P1 (shell) -> P2 (accordions) -> P3 (sidebar) -> P4 (feel + a11y). Run Gate 1 after every package; P0 must be mergeable alone.
5. **Global rules**: CLAUDE.md and AGENTS.md. Frontend only, no hardcoded model names, decision note in `docs/development/`, branch `feature/web-chat-ui`, no commits unless asked.

---

## Goal
Open the chat on a phone, an iPad and a laptop and get the same working product: the drawer
opens and its rows respond, the answer sits in a readable column with the agent's tool calls
folded into one line above it, any old conversation is two keystrokes away through search, and
a three-minute turn shows what it is doing without dragging the scroll position around.

## Why
- **Two states are broken today (measured).** At 390 px the drawer's dimming overlay covers the
  drawer itself, so every tap inside closes it. At exactly 768 px (iPad portrait) the sidebar is
  off-canvas and the menu button is hidden.
- **The phone layout wastes the screen.** At 390x844 the header is 114 px and the composer
  block 185 px, leaving 545 px for the transcript, or 348 px when the banner shows.
- **Wide screens have no reading column.** Lines are 1,528 px wide at 1920.
- **The sidebar does not scale.** No search, no grouping, titles cut at about 17 characters
  because tokens and date share the row, and rename/delete exist only on mouse hover.
- **Turns take minutes on this model.** The UI already receives every tool call and a 15 s
  heartbeat but shows a generic spinner and forces the scroll to the bottom on each token.

## What
### User-visible behaviour
- **Shell.** One 56 px header row: sidebar toggle, brand, conversation title, status chip, theme
  toggle. Transcript and composer share a centred column about 50rem wide.
- **Sidebar.** Static and collapsible at 1024 px and up (Ctrl/Cmd+B, remembered); a modal
  drawer below that. Search box, groups (Pinned, Today, Yesterday, Previous 7 days, Previous 30
  days, then month), a "..." menu per row (Rename, Pin, Export as Markdown, Delete), delete with
  a 5 s Undo toast.
- **Messages.** User messages are right-aligned bubbles that keep their line breaks. Assistant
  answers are plain text on the page background. Above each answer is one collapsed line, e.g.
  `3 NetBox calls · 1 error · 1m 14s`, that opens to the steps and usage. Below it is a short
  footer: elapsed, context %, trace link, Copy, and Retry on failed or cancelled turns.
- **During a turn.** A live line such as `Calling netbox_get_objects (dcim.site) · 42 s`. The
  view follows new text only while you are at the bottom; a "Jump to latest" button appears
  when you scroll up.
- **Composer.** Grows from one row to about eight, send/stop icon button inside the field, draft
  kept per conversation, text restored if a send fails.
- **Empty state.** Four starter prompts as buttons that send on click.
- **Theme.** Light / dark / system toggle, remembered, no flash on load.

### Technical requirements
- New dependencies in `frontend/package.json` only: `@vueuse/core`, `@vueuse/integrations`,
  `focus-trap` (the VueUse focus trap lives in integrations and needs that peer).
- New `frontend/tailwind.config.ts` with `darkMode: 'class'` and a `coarse` variant.
- One `Disclosure.vue` used by every expand/collapse in the app.
- `localStorage` schema stays readable by the old code: only optional fields are added.
- No change under `src/`. No change to chunk handling semantics in `useChatSocket.ts` other
  than the two fixes listed in Task 4.

### Success Criteria
- [ ] 390x844: open the drawer, `elementFromPoint` on "New conversation" is the button; tapping a row selects it; tapping outside closes the drawer.
- [ ] 768x1024 and 1023x768: sidebar toggle is visible and opens the drawer.
- [ ] 390x844 with no banner: transcript height is at least 60% of the viewport; no horizontal page overflow at 390, 768, 1024, 1440.
- [ ] 1920x1080: the widest paragraph in the transcript is at most 820 px.
- [ ] Keyboard only: Tab to a conversation, Enter selects it, open its menu, rename, Ctrl/Cmd+B collapses the sidebar, Ctrl/Cmd+K focuses search.
- [ ] Every expand/collapse control is a `<button>` with `aria-expanded` and `aria-controls`.
- [ ] Seeded message with `---`, `~~x~~`, a link and a 3-line user message renders a rule, a strike, a link with `target="_blank"`, and three lines.
- [ ] Theme toggle switches a scoped component's background (sidebar) and survives reload without a flash of the other theme.
- [ ] Live turn: progress line names the running tool; scrolling up during streaming is not undone; "Jump to latest" returns to the bottom.
- [ ] Failed send (backend stopped): the typed text is still in the composer.
- [ ] `npm run build` passes; `node --test` passes; `pytest tests/test_web_*.py` matches its pre-change result; `git diff` touches only the allow-listed paths in Gate 5.

## All Needed Context

### Reconciliation with current reality (READ FIRST)
- **Stack as installed:** Nuxt 3.20.1, Vue 3.5.25, Tailwind 3.4.18 via `@nuxtjs/tailwindcss`
  ^6.14, marked ^17, isomorphic-dompurify ^2.33, highlight.js ^11, Node 22.22.2. No
  `tailwind.config.*` exists, so Tailwind runs on defaults (`darkMode: 'media'`). No Pinia, no
  component library, no icon library, no frontend tests, no lint config. `typeCheck: false`.
- **SSR is on** (no `ssr: false` in `nuxt.config.ts`). Conversations load in `onMounted`
  (`useConversations.ts:290-300`), so the server renders the empty state. Keep SSR on; do not
  let persisted UI state change the server-rendered markup (see Gotchas).
- **State is three module-level singletons**: `useChatSocket` (574 lines), `useConversations`
  (318), `useServerStatus` (89). `useChatSocket()` registers lifecycle hooks only inside a
  component (`:523`). Follow that pattern for new composables.
- **A conversation id is the server thread id.** `createConversation()` asks the server
  (`new_conversation` -> `reset_complete`) and falls back to a client hex id
  (`useConversations.ts:115-130`). First mount with no conversations creates a local empty one
  (`:294-295`).
- **Measured on 2026-11-23** (Playwright, seeded data; screenshots in `.playwright-mcp/`):

  | Width | Finding |
  |---|---|
  | 1920 | paragraph width 1,528 px |
  | 1440 | message column 1,112 px; sidebar 288 px fixed |
  | 768 | `aside` at x = -288, toggle hidden |
  | 390 | header 114 px, composer block 185 px, banner 197 px, transcript 348 px (545 without banner); overlay rect 0,0,287x844 inside the aside; table 600 px inside a 284 px wrapper |

  Touch targets: drawer close 28x28, "Clear All" 36 px high. Textarea is 16 px (no iOS zoom).
- **Not measured:** a live streaming turn, real iOS/Android with the on-screen keyboard, widths
  between 768 and 1440. Treat scroll, streaming and keyboard-inset behaviour as unverified until
  Gate 4.
- **Package versions on npm on 2026-11-23:** `@vueuse/core` 15.1.0 (peer `vue ^3.5.0`),
  `@vueuse/integrations` 15.1.0, `focus-trap` 8.2.6. The API names below are from VueUse docs
  as known at writing; Task 1 verifies they exist in the installed version before use.
- **Server facts the UI must honour** (do not change them):
  - `DELETE /conversations/{id}` returns 204, 422 on a bad id, **409** while a turn runs on
    that thread (`src/web/api.py:162-173`).
  - `cancelled` and `error` chunks carry `rolled_back_messages`; **-1 means the rollback
    failed** (`src/web/session.py:153-178`, `:201`). The server's own cancel text is
    "Cancelled. The thread was rolled back to your previous question."
  - `tool_use` metadata is `{call_id, name, args}`; `tool_result` content is a preview of up
    to 2,000 characters with `truncated` (`src/web/events.py:140-147`).
  - `status` heartbeats arrive every 15 s with `elapsed_s` and `phase`.
  - There are no per-tool timings on the wire.

### Documentation & References
```yaml
# MUST READ - codebase
- file: PRPs/initials/netbox-web-chat-ui.md
  why: the review this PRP implements, with the operator's four decisions.

- file: frontend/pages/index.vue
  why: the whole shell. Header L12-53, banner L56-64, ChatInput disabled rule L80, send L221-232,
       shortcuts L255-271, layout CSS L296-352.
  critical: conversation switch watcher L176-195 calls loadMessages + setActiveThread; keep it.

- file: frontend/components/ConversationSidebar.vue
  why: overlay inside the aside L162-166; raw media query L180-189; list lock L122, L233-235;
       Clear All L78-82; hint L119.

- file: frontend/components/ConversationItem.vue
  why: row is a div L110-114; meta shares the title row L116-124; hover-only actions L206-209;
       relativeTime L27-41 has no timer; confirm() L103.

- file: frontend/components/ChatHistory.vue
  why: static prompts L10-18; index key L23; unconditional scrollToBottom L80-112; waiting
       indicator L38-47.

- file: frontend/components/ChatMessage.vue
  why: user text escaped without line breaks L83-84; ToolActivity + TurnFooter below content
       L31-41; duplicate pre/code CSS L207-217 vs L276-290; table min-width L237; always-dark
       hljs import L48; hover-only copy L153-157.

- file: frontend/components/ChatInput.vue
  why: rows=3 L10; clears before send result L100-112; no isComposing guard L120-126; unused
       editMode props L58-59 (leave them; edit-and-resend is out of scope).

- file: frontend/components/ToolActivity.vue
  why: data and status mapping to reuse (statusLabel L44-51, error/pending counts L39-42).
- file: frontend/components/TurnFooter.vue
  why: stats line L3-45, length warning L47-50, per-call table L52-77 move into TurnActivity.
- file: frontend/components/TokenLedger.vue
  why: becomes the body of the sidebar "Usage" disclosure; keep its computeds.
- file: frontend/components/ConnectionStatus.vue
  why: modelTitle L89-100 holds the detail lines for the status popover; class clash
       `status-error` L26 vs L60.
- file: frontend/components/ContextGauge.vue
  why: pct/trigger maths L38-55 to reuse inside the status popover.

- file: frontend/composables/useChatSocket.ts
  why: partialEntry L492-509 (the in-flight bubble, carries meta); currentToolCalls; elapsed
       timer L70-79; cancelled handler L305-310; sendMessage L407-428 returns false on failure.
- file: frontend/composables/useConversations.ts
  why: Conversation type L12-19; sort L80-82; updateConversation L135-155; delete L247-267;
       clear L280-284; bootstrap L290-300.
- file: frontend/utils/formatters.ts
  why: marked renderer L9-32; sanitizer allow-list L86-96; formatSeconds/formatTokens.
- file: frontend/utils/debug.ts
  why: add the dev-only seed helper here (Task 2).
- file: docs/setup/web-chat.md
  why: run book to refresh; ports 8010 / 3010.

# MUST READ - library docs
- url: https://vueuse.org/core/useStorage/
  critical: with SSR pass { initOnMounted: true } or the first client render reads storage
            and mismatches the server HTML.
- url: https://vueuse.org/core/useColorMode/
  section: storageKey, modes, selector/attribute options
- url: https://vueuse.org/integrations/useFocusTrap/
  critical: import from '@vueuse/integrations/useFocusTrap'; needs the focus-trap package.
- url: https://vueuse.org/core/useTextareaAutosize/
- url: https://vueuse.org/core/onClickOutside/
- url: https://vueuse.org/shared/refThrottled/
- url: https://vueuse.org/core/useResizeObserver/
- url: https://tailwindcss.com/docs/dark-mode
  section: Toggling dark mode manually ('class' / 'selector' strategy)
- url: https://tailwindcss.com/docs/plugins#adding-variants
- url: https://tailwindcss.nuxtjs.org/getting-started/configuration
  why: the Nuxt module picks up frontend/tailwind.config.ts and merges its own content globs.
- url: https://nuxt.com/docs/getting-started/seo-meta
  section: app.head / useHead script with innerHTML (the no-flash theme script)
- url: https://vuejs.org/api/composition-api-helpers.html#useid
  why: SSR-safe ids for aria-controls (Vue 3.5).
- url: https://www.w3.org/WAI/ARIA/apg/patterns/disclosure/
- url: https://www.w3.org/WAI/ARIA/apg/patterns/menu-button/
- url: https://nodejs.org/api/typescript.html#type-stripping
  why: `node --experimental-strip-types --test` runs the pure-util tests with no test framework.
- url: https://developer.mozilla.org/en-US/docs/Web/CSS/length#dynamic
  why: dvh units. Sources disagree on iOS keyboard behaviour; verify, do not assume.

# Design references (patterns, not code to copy)
- url: https://www.assistant-ui.com/docs/guides/chain-of-thought
  why: grouping tool steps into one collapsed block.
- url: https://elements.ai-sdk.dev/components/tool
  why: header / input / output structure of one tool step.
- url: https://jackiecurry.github.io/rad/components/collapsible-agent-steps.html
  why: collapsed summary must show step count and elapsed time.
- url: https://cloudscape.design/patterns/genai/history
  why: recency grouping of conversation history.
- url: https://www.npmjs.com/package/use-stick-to-bottom
  why: reference behaviour (70 px threshold, escape on user scroll). React-only; reimplement.
- url: https://medium.com/@disgcfrguy/the-scroll-problem-nobody-talks-about-when-building-ai-chat-interface-987c223cafc0
  why: content growth fires scroll events; detect intent from wheel/touch/keys instead.
```

### Current Codebase tree (relevant parts)
```
frontend/
├── nuxt.config.ts            # modules: @nuxtjs/tailwindcss; imports.dirs: types, utils
├── package.json              # scripts: build dev generate preview postinstall
├── app/app.vue               # NuxtRouteAnnouncer + NuxtPage
├── assets/css/main.css       # --app-header-h: 4.5rem; legacy unscoped .chat-* classes L13-48
├── pages/index.vue           # shell
├── components/               # BrandLogo ChatHistory ChatInput ChatMessage CompactionDivider
│                             # ConnectionStatus ContextGauge ConversationItem
│                             # ConversationSidebar LoadingSpinner TokenLedger ToolActivity
│                             # TurnFooter
├── composables/              # useChatSocket useConversations useServerStatus
├── types/chat.ts
├── utils/                    # formatters storage debug
├── public/                   # logo.svg, favicon.ico (0 bytes), robots.txt
└── frontend/                 # stray tree of empty folders
```

### Desired Codebase tree (files to add / modify)
```
frontend/
├── tailwind.config.ts                  # NEW  darkMode 'class', `coarse` variant
├── nuxt.config.ts                      # MOD  viewport meta, no-flash head script
├── package.json                        # MOD  3 deps, "test" script
├── assets/css/main.css                 # MOD  tokens, drop legacy classes, hljs token colours
├── pages/index.vue                     # MOD  shell, shortcuts, banner, drafts
├── components/
│   ├── Disclosure.vue                  # NEW  the one accordion primitive
│   ├── AppIcon.vue                     # NEW  inline SVG icon set (name prop)
│   ├── AppMenu.vue                     # NEW  menu-button popover (row menu)
│   ├── ToastHost.vue                   # NEW  aria-live toasts with an action
│   ├── ThemeToggle.vue                 # NEW
│   ├── StatusChip.vue                  # NEW  replaces ConnectionStatus + ContextGauge in the header
│   ├── TurnActivity.vue                # NEW  replaces ToolActivity + most of TurnFooter
│   ├── TurnProgress.vue                # NEW  live progress line
│   ├── SidebarSearch.vue               # NEW
│   ├── ChatHistory.vue                 # MOD  column, sticky scroll, prompts, jump button
│   ├── ChatMessage.vue                 # MOD  layout, actions, throttled markdown
│   ├── ChatInput.vue                   # MOD  autosize, draft v-model, IME, icon button
│   ├── ConversationSidebar.vue         # MOD  drawer/collapse, groups, usage panel
│   ├── ConversationItem.vue            # MOD  button row, two lines, menu
│   ├── TokenLedger.vue                 # MOD  body only (the toggle moves to Disclosure)
│   ├── ConnectionStatus.vue            # DEL  after StatusChip replaces it
│   ├── ContextGauge.vue                # DEL  maths move to StatusChip
│   ├── ToolActivity.vue                # DEL  after TurnActivity replaces it
│   └── TurnFooter.vue                  # DEL  after TurnActivity replaces it
├── composables/
│   ├── useUiState.ts                   # NEW  sidebar collapsed, group state, theme
│   ├── useToasts.ts                    # NEW
│   ├── useStickToBottom.ts             # NEW
│   └── useDrafts.ts                    # NEW
├── utils/
│   ├── conversationGroups.ts           # NEW  pure
│   ├── conversationSearch.ts           # NEW  pure
│   ├── toolSummary.ts                  # NEW  pure
│   ├── exportMarkdown.ts               # NEW  pure
│   ├── starterPrompts.ts               # NEW
│   ├── formatters.ts                   # MOD  sanitizer, link target
│   └── debug.ts                        # MOD  dev-only, seed helper
├── tests/                              # NEW  node:test files for the pure utils
│   ├── conversationGroups.test.ts
│   ├── conversationSearch.test.ts
│   ├── toolSummary.test.ts
│   └── exportMarkdown.test.ts
├── README.md                           # MOD
├── public/favicon.ico                  # DEL  (0 bytes; the head link uses logo.svg)
└── frontend/                           # DEL  empty tree
docs/development/2026-MM-DD_web-chat-ui.md   # NEW decision note (+ index line in README.md)
docs/setup/web-chat.md                       # MOD
.gitignore                                   # MOD  add .playwright-mcp/
```

### Known Gotchas of our codebase & Library Quirks
```
# CRITICAL (ConversationSidebar.vue:162-166, :176): the overlay is a child of an element with a
#   CSS transform. A transformed ancestor becomes the containing block for position: fixed, so
#   `fixed inset-0` covers the 288 px aside, not the page. The overlay MUST be a sibling of the
#   <aside> (or teleported to body). Never put a fixed element inside the sliding panel.

# CRITICAL (ConversationSidebar.vue:180 vs index.vue:17): `@media (max-width: 768px)` and
#   Tailwind `md:` (min-width: 768px) both match at 768. Do not write raw width media queries.
#   Use one breakpoint, `lg` (1024), with Tailwind `lg:` and `max-lg:` variants on both sides.

# CRITICAL (Tailwind dark mode + Vue scoped styles): every component uses scoped <style> with
#   `@apply dark:...`. After switching to darkMode 'class', confirm a scoped rule still matches:
#   load the page, add class="dark" to <html>, read getComputedStyle of `.conversation-sidebar`.
#   If the background does not change, switch the config to darkMode: 'selector' and re-check.
#   Do this in Task 1 before touching any component.

# CRITICAL (SSR): persisted UI state must not change server-rendered markup. Use
#   useStorage(key, default, undefined, { initOnMounted: true }) and drive layout that must be
#   right on first paint (theme, collapsed sidebar) from attributes set on <html> by the inline
#   head script, with CSS keyed on those attributes. useMediaQuery is false on the server:
#   use it for behaviour (focus trap on/off), never to choose which markup renders.

# CRITICAL (useChatSocket.ts:492-509): the in-flight bubble is a computed that builds a new
#   object on every token and is rendered through ChatMessage keyed by index. When the turn
#   ends the finished message lands at the same index, so the component instance (and any open
#   disclosure) survives. Keep that: key rows by `${conversationId}:${index}`, not by a new id.
#   The conversation id in the key fixes today's leak where open/closed state carries over to
#   the same index in another conversation.

# CRITICAL (wire protocol): do not change chunk handling beyond Task 4. `text` chunks are
#   deltas; `usage` arrives per model call; terminal chunks carry server-side totals that
#   terminalMetaFromWire (L124-133) prefers over client counters.

# GOTCHA: Esc is a global "stop the turn" key (index.vue:264-266) and fires even while the
#   rename input, a menu, a popover or the drawer has focus. Overlays must handle Esc first and
#   call preventDefault(); the global handler must return early on event.defaultPrevented and
#   when the target is an <input>.

# GOTCHA: Ctrl/Cmd+N is reserved by browsers and never reaches the page. Ctrl/Cmd+Shift+Delete
#   is the browser's "clear browsing data" shortcut and here wipes all conversations
#   (index.vue:267-270). Remove both. New conversation becomes Ctrl/Cmd+Shift+O.

# GOTCHA (formatters.ts:86-94): the sanitizer drops any tag not listed. `hr` and `del` are
#   missing, so `---` vanishes and ~~text~~ loses its strike. marked emits <del>, not <s>.
#   ALLOWED_ATTR already has target and rel, but the renderer never sets them.

# GOTCHA (ChatMessage.vue:207-217, 276-290): `pre` and inline `code` are styled twice; the later
#   block wins. Delete the first block rather than editing both.

# GOTCHA (main.css:13-48): unscoped legacy `.chat-header`, `.chat-title`, `.chat-subtitle`,
#   `.chat-main`, `.chat-message`, `.user-message`, `.assistant-message`, `.chat-container`
#   also match the scoped components. Remove the legacy block, then compare the header and one
#   message by eye; the scoped rules already win on specificity.

# GOTCHA (ConversationItem.vue:27-41): relativeTime is a computed over props only, so "Just now"
#   never ages. Drive it from a shared 60 s ticker ref (one interval for the whole list).

# GOTCHA (ConversationSidebar.vue:122, 233-235): `pointer-events-none` on the whole list during a
#   turn also blocks rename, pin and the menu. Only selection must be blocked
#   (handleSelectConversation already returns early at :56).

# GOTCHA (useConversations.ts:247-256): delete is fire-and-forget and ignores 409. With the undo
#   toast the DELETE is sent only after the 5 s window; on 409 restore the row and say why.

# GOTCHA (useConversations.ts:280-284 + index.vue:80): Clear All sets activeConversationId to
#   null and the composer is disabled whenever it is null, yet handleSendMessage (L221-224)
#   already creates a conversation on demand. Drop `|| !activeConversationId` from :disabled.

# GOTCHA (ChatInput.vue:100-107): the textarea is cleared before the parent knows whether
#   sendMessage() succeeded (it returns false when the socket is down, useChatSocket.ts:415).
#   Emits cannot return a value: lift the draft to the parent with v-model and clear on success.

# GOTCHA (node --test with type stripping): imports between .ts files need the explicit .ts
#   extension, and stripped files cannot use enums, namespaces or Nuxt auto-imports. Keep the
#   four util files pure, with `import type` only.

# GOTCHA: tables. `min-width: 600px` (ChatMessage.vue:237) forces a scrollbar for small tables
#   and `th { white-space: nowrap }` is what actually needs the width. Remove the min-width and
#   keep the wrapper's overflow-x. The `sticky top-0` thead inside an overflow-x wrapper does
#   nothing; remove it.

# GOTCHA: the "no memory" banner is correct for conversations that predate the checkpoint
#   database. Seeded test conversations always trigger it. Do not "fix" the condition
#   (index.vue:149-154); only shorten the presentation.
```

## Implementation Blueprint

### Architecture
```
index.vue (shell)
├── ConversationSidebar            static + collapsible >= lg, modal drawer < lg
│   ├── SidebarSearch
│   ├── Disclosure x N             date groups  ──> ConversationItem ──> AppMenu
│   └── Disclosure "Usage"         TokenLedger body + Clear all
├── header                         toggle · BrandLogo · title · StatusChip · ThemeToggle
│   └── StatusChip                 popover: model, backend, window, slot, queue, context bar
├── banner                         one line + Disclosure "Why?"
├── ChatHistory                    centred column, useStickToBottom, starter prompts
│   ├── ChatMessage
│   │   ├── TurnActivity           Disclosure: steps (nested Disclosure each) + usage table
│   │   ├── markdown body          throttled while streaming
│   │   └── footer line            elapsed · ctx % · trace · Copy · Retry
│   ├── TurnProgress               live line while a turn runs
│   └── "Jump to latest" button
├── ChatInput                      autosize, v-model draft, send/stop icon button
└── ToastHost
```
State stays in module-level singletons. New ones: `useUiState` (persisted UI preferences),
`useToasts` (queue), `useDrafts` (per-conversation text). `useStickToBottom` is per instance.

### Data models and structure
```typescript
// types/chat.ts (additive only)
export interface ChatMessage {
  // ...existing fields
  /** User message whose turn the server rolled back (cancel or error). */
  rolledBack?: boolean
}

// composables/useConversations.ts (additive only)
export interface Conversation {
  // ...existing fields
  pinned?: boolean
}

// localStorage keys
// 'netbox-web-chat-conversations'  existing, unchanged shape + optional fields above
// 'netbox-web-chat-ui'             { sidebarCollapsed: boolean, closedGroups: string[], usageOpen: boolean }
// 'netbox-web-chat-theme'          'light' | 'dark' | 'auto'   (read by the inline head script)
// 'netbox-web-chat-drafts'         Record<conversationId, string>

// utils/conversationGroups.ts
export interface ConversationGroup<T> { key: string; label: string; items: T[] }
export function groupConversations<T extends { updatedAt: string; pinned?: boolean }>(
  items: T[], now: Date
): ConversationGroup<T>[]
// order: pinned, today, yesterday, week ("Previous 7 days"), month ("Previous 30 days"),
// then 'YYYY-MM' keys labelled "October 2026", newest first. Empty groups are omitted.
// Day boundaries are local midnight, not 24 h windows.

// utils/toolSummary.ts
export function summariseToolCall(name: string, args: Record<string, unknown>): string
// netbox_get_objects      {object_type:'dcim.site', filters:{tenant_id:5}} -> "dcim.site where tenant_id=5"
// netbox_search_objects   {query:'Dunder'}                                 -> 'search "Dunder"'
// netbox_get_object_by_id {object_type:'dcim.device', object_id:12}        -> "dcim.device #12"
// anything else / missing keys -> compact JSON cut to 80 chars. Never throw.
export function summariseTurn(calls: { status: string }[], elapsedS: number): string
// "3 NetBox calls · 1 error · 1m 14s"; "1 NetBox call · 38.1 s"; pending adds "· 1 running"
```
Verify the real argument keys against one live `tool_use` chunk
(`./venv/bin/python scripts/ws_smoke.py "What sites do I have?"`) before fixing the summary
rules; fall back to compact JSON for any shape you did not see.

### Ordered task list
```yaml
Task 0: Baseline (no edits)
  RUN: git checkout -b feature/web-chat-ui
  RUN: cd frontend && npm run build                      # must pass before any change
  RUN: ./venv/bin/python -m pytest tests/test_web_*.py -q   # record pass/fail counts
  RUN: cd frontend && npx nuxi typecheck 2>&1 | tail -5  # record the error count; it is a baseline, not a gate
  KEEP: these three results in the decision note.

# ---------------- P0: defects (mergeable alone) ----------------
Task 1: Tooling
  RUN: cd frontend && npm install @vueuse/core @vueuse/integrations focus-trap
  RUN: the export check in Gate 1 (every VueUse function this PRP names must exist)
  CREATE frontend/tailwind.config.ts: darkMode 'class'; plugin adding variant
    `coarse` = '@media (pointer: coarse)'.
  VERIFY: scoped `@apply dark:` still matches under the class strategy (Gotcha 3). Until
    Task 8 adds the toggle, add class="dark" by hand in DevTools to check.
  MODIFY frontend/package.json: add script "test": "node --experimental-strip-types --test tests/"
  MODIFY .gitignore: add `.playwright-mcp/`
  DELETE frontend/frontend/ and frontend/public/favicon.ico

Task 2: Seed helper for manual and Playwright checks
  MODIFY frontend/utils/debug.ts: export seedDemoConversations() that writes 12 conversations
    spread over 70 days (one with a table, nested list, `---`, ~~strike~~, a link, a python code
    block, three tool calls incl. one validation_error with a truncated preview, usage meta; one
    3-line user message). Attach to window with the existing helpers.
  MODIFY frontend/pages/index.vue:91-94: load debug.ts only when `import.meta.dev`.

Task 3: Drawer and breakpoint
  MODIFY frontend/components/ConversationSidebar.vue:
    - root becomes a fragment: overlay first, then <aside>. Overlay `fixed inset-0 z-30 lg:hidden`.
    - DELETE the raw media query L180-189. Use classes on the aside:
      `max-lg:fixed max-lg:inset-y-0 max-lg:left-0 max-lg:z-40 max-lg:-translate-x-full`
      and `.open` -> `max-lg:translate-x-0`. Close button `lg:hidden`.
  MODIFY frontend/pages/index.vue:17: toggle button `lg:hidden` for now (Task 9 makes it universal).
  KEEP: emit('close') on select and on new conversation.

Task 4: Message correctness
  MODIFY frontend/components/ChatMessage.vue:
    - user content gets `whitespace-pre-wrap break-words` (L83-84 stays HTML-escaped).
    - delete the first pre/code block L207-217; delete table min-width L237 and the sticky thead.
    - lists: `list-outside pl-6` instead of `list-inside ml-4`.
  MODIFY frontend/utils/formatters.ts:
    - add 'hr', 'del' to ALLOWED_TAGS.
    - renderer.link: add target="_blank" rel="noopener noreferrer" (call the original renderer,
      then inject the attributes, as renderer.table does at L13-17).
  MODIFY frontend/composables/useChatSocket.ts:
    - 'cancelled' (L305-310): use chunk.content when rolled_back_messages >= 0; when it is -1 use
      "Cancelled, but the server could not roll the thread back. The model may still remember
      this question; start a new conversation if answers look off."
    - on 'cancelled' and on 'error' with kind 'agent' and rolled_back_messages >= 0: set
      rolledBack = true on the last user message.
  MODIFY frontend/types/chat.ts: add ChatMessage.rolledBack.

Task 5: Composer and input safety
  MODIFY frontend/components/ChatInput.vue:
    - replace the internal `message` ref with defineModel<string>('draft').
    - handleKeyDown: return when event.isComposing || event.keyCode === 229.
    - do not clear in handleSubmit; emit('send', text) only.
  MODIFY frontend/pages/index.vue:
    - hold the draft (plain ref for now; Task 14 makes it per conversation).
    - handleSendMessage: clear the draft only when sendMessage() returned true; otherwise toast
      "Not sent: no connection to the chat backend." (console.error until Task 7 adds toasts).
    - L80: `:disabled="!connectionState.connected"`.

Task 6: Sidebar reachability and dangerous shortcuts
  MODIFY frontend/components/ConversationItem.vue: the row's select target becomes a <button>
    (full-width, text-left) with aria-current="true" when active; action buttons become
    `opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 coarse:opacity-100`
    instead of `hidden group-hover:flex`; add aria-label to both.
  MODIFY frontend/components/ConversationSidebar.vue: remove `pointer-events-none` from
    .list-locked; keep a muted style on rows other than the active one and a title explaining
    "Wait for the running turn to finish (or press Stop)".
  MODIFY frontend/pages/index.vue: delete handleResetStorage and the Ctrl+Shift+Delete and
    Ctrl+N branches; Esc branch returns early on event.defaultPrevented or INPUT targets.
  MODIFY frontend/components/ChatHistory.vue:10-18: prompts become <button>s that emit
    'prompt'; index.vue sends it through handleSendMessage.
  CREATE frontend/utils/starterPrompts.ts with the four existing strings.
  GATE: run Gate 1 and the P0 rows of Gate 4. P0 ends here.

# ---------------- P1: shell and responsiveness ----------------
Task 7: Primitives
  CREATE components/AppIcon.vue: one <svg> with a `name` prop and a record of path data
    (menu, x, plus, search, chevron-right, dots, pencil, pin, download, trash, copy, check,
    refresh, send, stop, sun, moon, monitor, sidebar, arrow-down, external). 20x20 viewBox,
    currentColor, aria-hidden. Reuse the path data already inline in the components.
  CREATE composables/useToasts.ts + components/ToastHost.vue: push({ text, actionLabel?,
    onAction?, timeoutMs = 5000 }); host is `fixed bottom-24 inset-x-0`, role="status"
    aria-live="polite"; max three visible.
  CREATE composables/useUiState.ts: one useStorage('netbox-web-chat-ui', defaults, undefined,
    { initOnMounted: true, mergeDefaults: true }); expose sidebarCollapsed, closedGroups,
    usageOpen; mirror sidebarCollapsed to document.documentElement.dataset.sidebar.

Task 8: Theme
  MODIFY nuxt.config.ts app.head: add an inline script (innerHTML, placed in head) that reads
    'netbox-web-chat-theme' and 'netbox-web-chat-ui', then sets class "dark" and
    data-sidebar="collapsed" on <html> before first paint. Wrap in try/catch.
    Viewport meta becomes
    'width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content'.
  CREATE components/ThemeToggle.vue: useColorMode({ storageKey: 'netbox-web-chat-theme',
    modes: { light: '', dark: 'dark' } }) cycling auto -> light -> dark; icon monitor/sun/moon;
    aria-label states the current mode.
  MODIFY assets/css/main.css: hljs token colours as CSS variables for light and `.dark`
    (keyword, string, number, comment, attr, built_in, literal, title, punctuation);
    REMOVE the `highlight.js/styles/github-dark.css` import in ChatMessage.vue:48.
    Code block background: gray-100 light / gray-900 dark.

Task 9: Shell layout
  MODIFY assets/css/main.css: --app-header-h: 3.5rem; --chat-col: 50rem; delete legacy
    classes L13-48; add `@media (prefers-reduced-motion: reduce)` that disables the pulse and
    spin animations and transitions.
  MODIFY pages/index.vue:
    - .app-container: `h-screen` then `h-dvh` (later rule wins where supported).
    - header: single row, no flex-wrap. Left: sidebar toggle (always visible), BrandLogo
      (wordmark hidden below sm), title (truncate, text-base). Right: StatusChip, ThemeToggle.
      Remove the subtitle; the model name lives in StatusChip.
    - toggle: below lg opens the drawer; at lg and up flips sidebarCollapsed. Ctrl/Cmd+B does
      the same. Ctrl/Cmd+Shift+O = new conversation. Ctrl/Cmd+K focuses sidebar search
      (opening the sidebar first if needed).
  MODIFY components/ConversationSidebar.vue: at lg+, `html[data-sidebar=collapsed] aside`
    gets width 0 / hidden with a 150 ms transition. Add safe-area left padding.
    Drawer mode (useMediaQuery('(max-width: 1023.98px)') && isOpen): role="dialog"
    aria-modal="true" aria-label="Conversations", useFocusTrap activated on open, Esc closes
    with preventDefault, focus returns to the toggle.
  CREATE components/StatusChip.vue: a button showing one dot (red disconnected, amber
    connecting or busy, green idle), a shortened model name (max 18 ch, full name in title),
    "busy"/"idle", "queued N" when > 0, and the context % once it is >= 50 (amber) or >= 85
    (red). Click opens a popover (onClickOutside + Esc) with the lines from
    ConnectionStatus.vue:89-100, the context bar with the compaction marker
    (ContextGauge.vue:38-55), the connection error text and the Reconnect button.
    Below sm show only the dot and state word.
  DELETE components/ConnectionStatus.vue, components/ContextGauge.vue after StatusChip works.

Task 10: Transcript column and message layout
  MODIFY components/ChatHistory.vue: inner wrapper `mx-auto w-full max-w-[var(--chat-col)]
    px-4`; key rows by `${conversationId}:${index}` (new prop conversationId).
  MODIFY components/ChatMessage.vue:
    - user: right-aligned bubble, `max-w-[85%] rounded-2xl px-4 py-2.5`, no role label;
      rolledBack adds opacity-60 and a small "not in the model's memory" caption.
    - assistant: no bubble, no side margin; role label removed; timestamp moves to the footer
      line's title attribute.
    - notice: compact amber left border.
  MODIFY components/ChatInput.vue: same centred column; one rounded-2xl field containing the
    textarea and an icon button (send, or stop while processing); rows="1";
    useTextareaAutosize; max-height 12rem with overflow-y auto; bottom padding
    `max(0.75rem, env(safe-area-inset-bottom))`; hint line only while focused or processing;
    on `(pointer: coarse)` Enter inserts a newline and only the button sends.
  MODIFY pages/index.vue banner: one line "The model no longer remembers this conversation."
    + "Why?" disclosure (Task 11) with the existing sentence + "New conversation" + dismiss.
  GATE: Gate 1 and the P1 rows of Gate 4.

# ---------------- P2: accordions ----------------
Task 11: Disclosure primitive
  CREATE components/Disclosure.vue (see pseudocode). Replace nothing yet.

Task 12: Turn activity
  CREATE utils/toolSummary.ts + tests/toolSummary.test.ts.
  CREATE components/TurnActivity.vue: props toolCalls, meta, nCtx, isStreaming.
    - summary slot: summariseTurn(...); error and running pills as in ToolActivity.vue:6-7.
    - body: ordered list of steps; each step is a nested Disclosure whose summary is
      status pill + tool name + summariseToolCall(); body shows "Arguments" (JSON.stringify
      with 2-space indent, in <pre>) and "Result" (the preview, pretty-printed when it parses
      as JSON, plus the truncated note from ToolActivity.vue:18-19).
    - last panel "Usage": the per-call table from TurnFooter.vue:52-77 and the totals that the
      stats line showed (model calls, in/cached, out, prefill, decode).
    - open while isStreaming and no answer text yet; closes once text starts, unless the user
      toggled it by hand during this turn.
    - render nothing when there are no tool calls and no usage calls.
  MODIFY components/ChatMessage.vue: order is TurnActivity, body, footer line. Footer line:
    formatSeconds(elapsed) · ctx N% · badges (compacted / cancelled / output budget hit) ·
    trace link · Copy · Retry. Keep the length warning text from TurnFooter.vue:47-50.
    Copy is always visible on coarse pointers. Retry shows only when finishReason is
    error, cancelled, disconnected or length, only on the last assistant message, and resends
    the nearest preceding user message through the normal send path.
  DELETE components/ToolActivity.vue, components/TurnFooter.vue.

Task 13: Other disclosures
  MODIFY components/TokenLedger.vue: drop its own toggle; export the body.
  MODIFY components/ConversationSidebar.vue: footer becomes Disclosure "Usage" (summary:
    the read/written/time line from TokenLedger.vue:7) containing the ledger body and a
    "Clear all conversations" button. Open state from useUiState().usageOpen.
  MODIFY utils/formatters.ts + ChatMessage.vue: after render, a table with more than 15 body
    rows or a code block with more than 25 lines is clamped (max-height + fade) with a
    "Show all N rows/lines" button under it. Do this in onMounted/onUpdated on the rendered
    DOM of finished messages only (not while streaming); keep the sanitizer as the last step
    over the HTML string.
  GATE: Gate 1, Gate 2, the P2 rows of Gate 4.

# ---------------- P3: sidebar ----------------
Task 14: Data helpers
  CREATE utils/conversationGroups.ts, utils/conversationSearch.ts, utils/exportMarkdown.ts
    and their tests. Search: case-insensitive substring over title and message content,
    returns [{ conversation, snippet }] with about 60 chars around the first body match.
  MODIFY composables/useConversations.ts:
    - Conversation.pinned; togglePin(id).
    - startNewConversation(): if the active conversation has no messages, keep it and return
      it; else if any conversation has no messages, activate that one; else create.
    - deleteConversation(id) splits into removeLocal(id) -> returns the removed object and its
      index, restoreLocal(conv, index), and deleteOnServer(id) -> Promise<'ok'|'busy'|'failed'>
      (409 -> 'busy').
    - clearAllConversations(): also deleteOnServer for every id (fire-and-forget).
  CREATE composables/useDrafts.ts: useStorage map; get(id), set(id, text), clear(id).
    index.vue binds ChatInput's draft to the active conversation's entry.

Task 15: Sidebar UI
  CREATE components/SidebarSearch.vue: input with search icon, clear button, 120 ms debounce,
    aria-label "Search conversations"; Esc clears then blurs.
  CREATE components/AppMenu.vue: trigger button (aria-haspopup="menu", aria-expanded) and a
    teleported, fixed-position role="menu" placed from the trigger's getBoundingClientRect
    (flip up when there is no room below); arrow keys, Home/End, Enter, Esc
    (preventDefault), onClickOutside, closes on list scroll.
  MODIFY components/ConversationItem.vue: two lines (title; then relative time, plus a pulsing
    dot and "running" when this thread's turn is in flight). Context tokens move to the row's
    title tooltip. Menu items: Rename (existing inline input), Pin/Unpin, Export as Markdown,
    Delete. Relative time reads a shared `now` ref ticking every 60 s. The cold-prefill hint
    (ConversationSidebar.vue:119) becomes part of the tooltip on non-active rows.
  MODIFY components/ConversationSidebar.vue: keep the full-width "New conversation" button
    (do not reduce it to an icon), then SidebarSearch, then either search results (flat list with snippets, "No matches" state)
    or groups from groupConversations(), each a Disclosure whose closed state is stored in
    useUiState().closedGroups. Wrap the list in <nav aria-label="Conversations">.
    Delete flow: removeLocal -> toast "Conversation deleted" with Undo (5 s) ->
    on timeout deleteOnServer; 'busy' -> restoreLocal + toast "A turn is running on that
    conversation; it was not deleted." On pagehide flush pending deletes with
    fetch(url, { method: 'DELETE', keepalive: true }). Delete is disabled for the thread whose
    turn is in flight. "Clear all" keeps a confirm() (it cannot be undone).
  GATE: Gate 1, Gate 2, the P3 rows of Gate 4.

# ---------------- P4: feel and accessibility ----------------
Task 16: Scrolling and progress
  CREATE composables/useStickToBottom.ts (see pseudocode).
  MODIFY components/ChatHistory.vue: replace the three scroll watchers L88-112; show a
    floating "Jump to latest" button (arrow-down icon, aria-label) when detached; re-pin when
    the user sends and when the conversation changes.
  CREATE components/TurnProgress.vue: replaces the waiting indicator (ChatHistory.vue:38-47)
    and the "Working on it" placeholder (ChatMessage.vue:27-29). Text, in priority order:
    queued with position; queued; a pending tool -> `Calling ${name} (${summary}) · ${t}`;
    answer text streaming -> `Writing the answer · ${t}`; otherwise
    `Waiting for the model · ${t}`. `t` = formatSeconds(elapsedS). Visible for the whole turn.

Task 17: Rendering cost
  MODIFY components/ChatMessage.vue: while isStreaming render from refThrottled(content, 80,
    true, true); finished messages render from the plain computed.

Task 18: Accessibility pass
  - ChatHistory container: role="log" aria-label="Conversation"; the in-flight message
    aria-busy="true". One sr-only aria-live="polite" region in index.vue announces
    "Assistant is working" at turn start and "Answer ready" / "Turn cancelled" / "Turn failed"
    at the end. Do not put aria-live on streamed text.
  - Every icon-only button has aria-label. Every interactive element shows a
    focus-visible ring (add one shared `.focus-ring` utility class in main.css).
  - Replace `text-gray-400` on text of 12 px or smaller with gray-500 (light) / gray-400
    (dark); raise 10 px and 11 px text to text-xs except the uppercase status pills.
  - Icon buttons get `coarse:min-h-11 coarse:min-w-11`.
  - ChatInput textarea gets aria-label.

Task 19: Docs and wrap-up
  MODIFY frontend/README.md: features, shortcuts, storage keys, drop the "in-process memory" line.
  MODIFY docs/setup/web-chat.md: shortcuts table, "Known limits" (no server-side history
    restore; iOS keyboard behaviour if Gate 4 could not verify it).
  CREATE docs/development/2026-MM-DD_web-chat-ui.md: what changed, Task 0 baselines, Gate 4
    results per width, anything not verified. ADD the index line to docs/development/README.md.
  MODIFY CLAUDE.md / AGENTS.md only if the frontend line in the tree needs it. TODO.md UI/UX
    items: tick or reword the stale ones.
  RUN: all gates.
```

### Per-task pseudocode
```vue
<!-- Task 11: components/Disclosure.vue -->
<script setup lang="ts">
const open = defineModel<boolean>('open', { default: false })
const props = withDefaults(defineProps<{ lazy?: boolean; flush?: boolean }>(), { lazy: true })
const id = useId()                       // SSR-safe, Vue 3.5
const everOpened = ref(open.value)
watch(open, v => { if (v) everOpened.value = true })
</script>
<template>
  <div class="disclosure">
    <button type="button" class="disclosure-summary focus-ring"
            :aria-expanded="open" :aria-controls="id" @click="open = !open">
      <AppIcon name="chevron-right" class="disclosure-chevron" :class="{ 'rotate-90': open }" />
      <slot name="summary" :open="open" />
    </button>
    <!-- grid 0fr -> 1fr animates height without measuring; inert keeps closed content
         out of the tab order and the accessibility tree -->
    <div :id="id" class="disclosure-panel" :class="{ open }" :inert="!open">
      <div class="min-h-0 overflow-hidden">
        <slot v-if="!lazy || everOpened" />
      </div>
    </div>
  </div>
</template>
<style scoped>
.disclosure-panel { display: grid; grid-template-rows: 0fr; transition: grid-template-rows 150ms ease; }
.disclosure-panel.open { grid-template-rows: 1fr; }
@media (prefers-reduced-motion: reduce) { .disclosure-panel { transition: none; } }
</style>
```
```typescript
// Task 16: composables/useStickToBottom.ts
export function useStickToBottom(container: Ref<HTMLElement | undefined>, content: Ref<HTMLElement | undefined>) {
  const THRESHOLD = 70                       // px from the bottom that still counts as "at bottom"
  const pinned = ref(true)
  const distance = () => { const el = container.value!; return el.scrollHeight - el.scrollTop - el.clientHeight }
  const toBottom = (smooth = false) => container.value?.scrollTo({ top: container.value.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })

  // Intent comes from input devices, never from the scroll event alone: streamed content
  // growth also fires scroll events and would look like the user scrolling up.
  const release = () => { if (distance() > THRESHOLD) pinned.value = false }
  useEventListener(container, 'wheel', (e: WheelEvent) => { if (e.deltaY < 0) pinned.value = false }, { passive: true })
  useEventListener(container, 'touchmove', () => requestAnimationFrame(release), { passive: true })
  useEventListener(container, 'keydown', (e: KeyboardEvent) => { if (['PageUp', 'ArrowUp', 'Home'].includes(e.key)) pinned.value = false })
  // Re-pin when the user comes back to the bottom by any means.
  useEventListener(container, 'scroll', () => { if (distance() <= THRESHOLD) pinned.value = true }, { passive: true })
  // Follow growth only while pinned.
  useResizeObserver(content, () => { if (pinned.value) toBottom() })

  const jumpToLatest = () => { pinned.value = true; toBottom(true) }
  return { pinned, jumpToLatest, pin: () => { pinned.value = true; nextTick(() => toBottom()) } }
}
```
```typescript
// Task 15: delete with undo (ConversationSidebar.vue)
const pending = new Map<string, ReturnType<typeof setTimeout>>()
const requestDelete = (id: string) => {
  const removed = removeLocal(id)                       // { conversation, index } | null
  if (!removed) return
  const commit = async () => {
    pending.delete(id)
    const result = await deleteOnServer(id)             // 'ok' | 'busy' | 'failed'
    if (result === 'busy') {
      restoreLocal(removed.conversation, removed.index)
      toasts.push({ text: 'A turn is running on that conversation; it was not deleted.' })
    }                                                   // 'failed': backend down, keep the local delete (as today)
  }
  pending.set(id, setTimeout(commit, 5000))
  toasts.push({
    text: 'Conversation deleted', actionLabel: 'Undo', timeoutMs: 5000,
    onAction: () => { clearTimeout(pending.get(id)); pending.delete(id); restoreLocal(removed.conversation, removed.index) }
  })
}
```
```typescript
// Task 8: inline head script (nuxt.config.ts app.head.script[0].innerHTML), kept tiny
(function () { try {
  var t = localStorage.getItem('netbox-web-chat-theme') || 'auto';
  var dark = t === 'dark' || (t === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches);
  var h = document.documentElement; if (dark) h.classList.add('dark');
  var ui = JSON.parse(localStorage.getItem('netbox-web-chat-ui') || '{}');
  if (ui.sidebarCollapsed) h.dataset.sidebar = 'collapsed';
} catch (e) {} })();
// CHECK: what useColorMode writes for 'auto' under the chosen storageKey in the installed
// version, and make this script read the same values.
```

### Integration Points
```yaml
BACKEND: none. src/web is read-only for this PRP. Routes used are the existing ones:
  DELETE /conversations/{id}, GET /conversations/{id}/usage, GET /conversations/{id}/traces,
  GET /status, WS /ws/chat.
STORAGE: three new localStorage keys (see Data models). The conversations key keeps its shape.
CONFIG: no new env vars. nuxt.config.ts gains head entries only.
DEPENDENCIES: @vueuse/core, @vueuse/integrations, focus-trap (frontend/package.json + lockfile).
DOCS: frontend/README.md, docs/setup/web-chat.md, docs/development note + index line.
```

## Validation Loop

### Gate 1 - build and dependency check (after every package)
```bash
cd frontend
npm run build                      # Expected: build succeeds, no new warnings about missing components
node -e "Promise.all([import('@vueuse/core'), import('@vueuse/integrations/useFocusTrap')]).then(([c, f]) => { const need = ['useStorage','useColorMode','useMediaQuery','useEventListener','useResizeObserver','useTextareaAutosize','onClickOutside','refThrottled','refDebounced']; const missing = need.filter(k => typeof c[k] !== 'function'); if (typeof f.useFocusTrap !== 'function') missing.push('useFocusTrap'); console.log(missing.length ? 'MISSING ' + missing : 'ok'); process.exit(missing.length ? 1 : 0) })"
# Expected: ok. If something is missing in the installed version, read its docs page and adapt.
grep -rn "max-width: 768px\|▸\|▾" components pages   # Expected after P2: no output
grep -rn "confirm(" components pages | wc -l          # Expected after P3: 1 (Clear all only)
npx nuxi typecheck 2>&1 | tail -3  # Expected: error count not higher than the Task 0 baseline
```

### Gate 2 - pure-function tests (no browser, no backend)
```bash
cd frontend && npm test
# Expected: all tests pass. Minimum cases:
#  conversationGroups: pinned first; item at 23:59 yesterday is "Yesterday" not "Today";
#    8 days old -> "Previous 30 days"; 40 days old -> month label; empty groups omitted.
#  conversationSearch: matches title and body, case-insensitive; empty query returns [].
#  toolSummary: the three known tools; unknown tool; args = {} ; args with a circular-free
#    nested filter; never throws.
#  exportMarkdown: user + assistant + notice + compaction entries; title with slashes.
```

### Gate 3 - backend unchanged
```bash
./venv/bin/python -m pytest tests/test_web_*.py -q   # Expected: same counts as Task 0
git diff --stat master -- src/ tests/               # Expected: empty
```

### Gate 4 - browser, with the Playwright MCP tools
Start `./venv/bin/python -m src.web` and `cd frontend && npm run dev`. Use
`browser_navigate`, `browser_resize`, `browser_evaluate`, `browser_click`, `browser_press_key`,
`browser_emulate_media`, `browser_take_screenshot`. Seed with `window.seedDemoConversations()`
then reload. Run at 390x844, 768x1024, 1024x768 and 1440x900, light and dark. Record each row
as pass / fail / not run in the decision note; do not report a row you did not run.

| # | Package | Check | Expected |
|---|---|---|---|
| 1 | P0 | 390: open drawer, `document.elementFromPoint(100,110)` | inside the "New conversation" button |
| 2 | P0 | 390: click a row in the drawer | conversation changes, drawer closes |
| 3 | P0 | 768 and 1023: sidebar toggle `offsetParent !== null` | true; click opens the drawer |
| 4 | P0 | seeded rich conversation | `hr`, `del`, `a[target=_blank]` present; user message height > 2 lines |
| 5 | P0 | Tab from the page top | reaches a conversation row; Enter selects it |
| 6 | P1 | all widths: `documentElement.scrollWidth > innerWidth` | false |
| 7 | P1 | 390, banner dismissed: `.chat-history` clientHeight / innerHeight | >= 0.60 |
| 8 | P1 | 1920x1080: max `getBoundingClientRect().width` of `.message-content p` | <= 820 |
| 9 | P1 | theme toggle, then `getComputedStyle(aside).backgroundColor`; reload | changes; persists; no light frame in a screenshot taken at load |
| 10 | P1 | 1440: Ctrl+B twice | sidebar hides and returns; state survives reload |
| 11 | P2 | `document.querySelectorAll('button[aria-expanded]')` vs elements with a chevron | every disclosure has both aria attributes |
| 12 | P2 | seeded turn: summary text | `3 NetBox calls · 1 error · 1m 14s`; opens to 3 steps + Usage |
| 13 | P3 | type "vlan" in search | only matching rows, snippet shown; clear restores groups |
| 14 | P3 | delete a row, click Undo; delete again and wait 6 s | row returns; then gone, one DELETE in `browser_network_requests` |
| 15 | P3 | pin a row | appears under "Pinned" after reload |
| 16 | P4 | live turn "What sites do I have?" | progress line names a tool; scroll up stays put; Jump to latest works; footer line appears |
| 17 | P4 | press Stop on a second live turn | server cancel text shown; user bubble marked rolled back |
| 18 | P4 | stop the backend, type, press Enter | text still in the composer; toast shown |
| 19 | P4 | `browser_emulate_media` reducedMotion: reduce | no running animations (`document.getAnimations().length === 0` when idle) |

Rows 16 and 17 need the model server. If it is down, mark them "not run" and say so; rows 1-15
and 18-19 do not need it.

### Gate 5 - comparability
```bash
git diff --name-only master | grep -v -E '^(frontend/|docs/|PRPs/|\.gitignore$|CLAUDE\.md$|AGENTS\.md$|TODO\.md$)'
# Expected: no output
./venv/bin/python scripts/ws_smoke.py "What sites do I have?" --usage   # Expected: unchanged protocol output
```

## Final validation Checklist
- [ ] Gate 1-3 commands pass; Gate 5 prints nothing.
- [ ] Gate 4 table filled in for four widths and both themes, with screenshots in `.playwright-mcp/` (untracked).
- [ ] Old conversations in `localStorage` load unchanged (open one created before this change).
- [ ] No raw width media query, no unicode toggle glyphs, no emoji icons left in `frontend/components`.
- [ ] Deleted components have no remaining references (`grep -rn "ToolActivity\|TurnFooter\|ContextGauge\|ConnectionStatus" frontend --include=*.vue --include=*.ts` is empty).
- [ ] `frontend/README.md`, `docs/setup/web-chat.md`, decision note and its index line updated.
- [ ] Anything not verified (iOS keyboard, real devices) is listed in the decision note.

## Anti-Patterns to Avoid
- ❌ Don't put a `position: fixed` overlay inside a transformed or filtered element.
- ❌ Don't write raw `@media (max-width: ...)` queries; one breakpoint, Tailwind variants only.
- ❌ Don't decide "user scrolled up" from the scroll event alone; streamed growth fires it too.
- ❌ Don't put `aria-live` on the streaming text; announce start and finish only.
- ❌ Don't render different markup on the server from persisted client state.
- ❌ Don't touch `src/`, the chunk types, or the meaning of existing `localStorage` fields.
- ❌ Don't add a component library, an icon package, Pinia or a test framework.
- ❌ Don't add "Retry" to successful answers: it would resend the question into the same thread, not regenerate.
- ❌ Don't hardcode a model name anywhere in the UI text.
- ❌ Don't report a Gate 4 row as passed without running it.

## Out of scope (explicit)
Model picker (`GET /models`), per-tool timings (not on the wire), restoring transcripts from
`GET /conversations/{id}/messages`, edit-and-resend, reasoning display, auth, a component
library or design-system migration, virtualised message lists, i18n, a frontend unit-test
framework (the `node --test` files cover pure utilities only), turning `typeCheck` on.

## Future enhancements
1. Edit-and-resend once the history API can truncate a thread (noted in the first PRP).
2. Per-step timings in the activity block if the backend adds them to `tool_result`.
3. Server-side conversation list so history follows the operator across browsers.
4. A component test layer (Vitest + Vue Test Utils) if the UI keeps growing.

## Confidence: 7/10
High because every defect has a file:line and a browser measurement, the work is frontend-only
with the wire protocol untouched, each package ends in a runnable gate, and the pure logic
(grouping, search, summaries) is unit-tested without new tooling.

The -3: (1) it is a large single PRP, about 19 tasks across most of the frontend, so a one-pass
run is likely to need a fix round at Gate 4; (2) the VueUse 15 API and the Tailwind class
strategy inside Vue scoped styles were not exercised in this repo, only planned, which is why
Task 1 checks both before anything depends on them; (3) streaming, scrolling and the mobile
keyboard were never observed live, and real iOS behaviour cannot be verified with desktop
Playwright at all.
