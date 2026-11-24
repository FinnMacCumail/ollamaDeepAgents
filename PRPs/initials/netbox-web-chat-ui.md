# FEATURE

A UI/UX refresh of the NetBox web chat frontend (`frontend/`, Nuxt 3 + Tailwind, served on
:3010). The chat works, but a browser review on 2026-11-23 found two broken responsive states,
a sidebar that stops scaling after a dozen conversations, and a transcript layout that buries
the answer under diagnostics. Five work packages, in priority order:

1. **Fix the broken states (P0).** The mobile drawer is unusable, 768 px has no sidebar at all,
   and several small defects lose user input or hide content. List in "Review findings" below.
2. **App shell and responsiveness (P1).** Centred reading column, single-row header, a composer
   that grows with its text, `dvh` + safe-area handling, working desktop sidebar collapse.
3. **Accordions (P2).** One reusable disclosure component, used for the per-turn agent activity,
   sidebar date groups, the usage panel, the status details and long results.
4. **Conversations sidebar (P3).** Search, date grouping, pinning, readable rows, an always
   reachable row menu, undo instead of `confirm()`.
5. **Snappier feel and accessibility (P4).** Sticky-bottom scrolling, live progress line,
   clickable starter prompts, message actions, throttled markdown rendering, ARIA and focus.

Hard constraints: frontend only. No change to `src/web/` or the wire protocol, and nothing in
`src/agents`, middleware, skills or prompts (eval comparability). No UI framework swap: keep
Tailwind and hand-written components. The `localStorage` conversation schema stays readable by
the old code (new fields optional). No server-side conversation catalogue (same decision as the
persistence PRP).

# USER VALUE

As the operator of the local NetBox assistant,
I want the chat to read like a modern assistant UI on my laptop, tablet and phone, with the
answer first and the agent's working details one click away,
so that I can find an old conversation quickly, follow a multi-minute turn without losing my
place, and use the tool from any device without hitting dead controls.

# REVIEW FINDINGS (2026-11-23)

Method: code read of every file under `frontend/`, then Playwright MCP against the running dev
server at 1440x900, 1920x1080 (dark), 768x1024 and 390x844. The transcript views used 12 seeded
`localStorage` conversations (table, lists, code, three tool calls, usage footers).

Not tested: a live streaming turn (no query was sent, so the model slot and server threads were
left alone), real iOS/Android browsers with the on-screen keyboard, and widths between 768 and
1440. Streaming and scroll findings below come from the code, not from observation.

Screenshots are in `.playwright-mcp/ui-review-*.png` (untracked; delete when done).

## Is it responsive?

Partly. There is no horizontal page overflow at 390 px and the textarea is 16 px (no iOS zoom),
but two states are broken and the phone layout wastes most of the screen.

| Width | Result |
|---|---|
| 1920 | Works. Text lines are 1,528 px wide: no max-width on the message column. |
| 1440 | Works. Message column 1,112 px. Sidebar fixed at 288 px, cannot be collapsed. |
| 768 (iPad portrait) | **Broken.** Sidebar is off-canvas (`x = -288`) and the hamburger is hidden. No way to reach conversations. |
| 390 (phone) | **Broken drawer**, cramped transcript. Details below. |

- **Mobile drawer is dead (measured).** The dimming overlay is rendered inside the transformed
  `<aside>`, so it covers the drawer (0,0,287x844) instead of the page. `elementFromPoint` on
  "New conversation" returns the overlay. Every tap inside the drawer just closes it, and the
  drawer is dimmed while the page behind stays bright.
  `ConversationSidebar.vue:162-166, 294-296`.
- **768 px gap.** CSS uses `@media (max-width: 768px)`; Tailwind `md:` is `min-width: 768px`.
  Both apply at exactly 768. `ConversationSidebar.vue:180-189`, `index.vue:16-24`.
- **Phone chrome eats the screen.** Header 114 px (wraps to two rows) + composer block 185 px
  leaves 545 of 844 px for the transcript; with the "no memory" banner (197 px tall at this
  width) it is 348 px.
- **Header clips.** At 390 px the title reads "List the sites f...", and the status cluster runs
  off the right edge. The model name is shown twice (subtitle and status pill).
- **Tables.** `min-width: 600px` forces sideways scrolling even for a 3-column table
  (`ChatMessage.vue:237`).
- **Touch targets.** Drawer close button 28x28, "Clear All" 36 px high. Rename, delete and copy
  appear on hover only, so they do not exist on touch.
- **Viewport.** `h-screen` (100vh) only; no `dvh`, no safe-area insets. Expect the composer to
  sit under the browser toolbar on iOS (not verified on a device).

## Defects found (P0 list)

1. Mobile drawer overlay covers the drawer (above).
2. Sidebar unreachable at exactly 768 px (above).
3. Multi-line user messages collapse onto one line (confirmed; `ChatMessage.vue:83-84`).
4. Markdown `---` and `~~strike~~` are stripped by the sanitizer allow-list (confirmed;
   `utils/formatters.ts:86-92`). Links open in the same tab and leave the app.
5. Starter prompts in the empty state are plain list items, not clickable
   (`ChatHistory.vue:4-19`).
6. Conversation rows are `<div>`s with no `tabindex`: no keyboard selection. Rename/delete are
   `display:none` until hover (`ConversationItem.vue:206-209`).
7. Ctrl+B toggles a flag that only matters below 768 px, so it does nothing on desktop.
8. Auto-scroll jumps to the bottom on every streamed token with no "user scrolled up" check
   (`ChatHistory.vue:80-117`).
9. The composer clears before the send is known to have worked; a failed send loses the text
   (`ChatInput.vue:107`, `index.vue:228-230`). No IME composition guard on Enter.
10. After "Clear All" the composer stays disabled until "New conversation" is clicked, and the
    server threads are not deleted (`useConversations.ts:280-284`, `index.vue:80`).
11. Cancel text always says "rolled back", even when the server reports
    `rolled_back_messages: -1` (`useChatSocket.ts:305-310`).
12. Ctrl/Cmd+Shift+Delete silently wipes all conversations (`index.vue:267-270`); it is also the
    browser's "clear browsing data" shortcut.
13. Header label glitch: "Context16,200 / 131,072" has no gap between label and value.
14. Housekeeping: duplicated `pre`/`code` CSS in `ChatMessage.vue`, debug helpers logged to the
    console on every load, empty `frontend/frontend/` tree, 0-byte `favicon.ico`, stale
    `frontend/README.md` (still says backend memory is in-process).

## What ChatGPT-style interfaces do that this one does not

Sources are design-system docs and published teardowns (list at the end), not first-hand
inspection of ChatGPT or Claude, so product-specific details are approximate.

| Pattern | Common practice | Here today |
|---|---|---|
| Reading column | Centred, capped width (about 48rem) | Full width; 1,528 px lines at 1920 |
| Composer | Rounded, auto-growing, send button inside, centred on empty state | Fixed 3-row box, separate hint row and button |
| Starter prompts | Clickable pills | Static text |
| Sidebar | Collapsible, search first, grouped by recency, pinned items | Flat list, no search, no collapse |
| Agent steps | One collapsed "worked for N s, M steps" block above the answer | Tool box and stats line below the answer |
| Message actions | Copy / retry / edit, always visible on touch | Copy only, hover only |
| Scrolling | Follow only while near the bottom, "jump to latest" button | Always yanks to bottom |
| History rows | Title first, metadata secondary | Title shares one line with tokens and date |

## How accordions should be used

Build one `Disclosure.vue` (a real `<button aria-expanded aria-controls>`, chevron icon, height
animation via `grid-template-rows: 0fr -> 1fr`, off under `prefers-reduced-motion`) and replace
the four hand-rolled `▸/▾` toggles with it. Independent panels, not one-open-at-a-time.

1. **Turn activity (highest value).** Move tool calls above the answer and merge them with the
   stats footer into one block per assistant turn.
   - Collapsed summary: `3 NetBox calls · 1 corrected · 1m 14s`.
   - Open while the turn streams, with the current step live; collapse when the answer starts.
   - Each step is a nested disclosure: status, tool name, a human summary
     (`dcim.site where tenant_id=5`), then pretty-printed args and the result preview.
   - A last "Usage" panel holds the per-call token/timing table that `TurnFooter.vue` shows now.
     Under the answer keep only a one-line footer: elapsed, context %, trace link.
2. **Sidebar date groups.** Pinned / Today / Yesterday / Previous 7 days / Previous 30 days /
   month headings, each collapsible, state remembered in `localStorage`.
3. **Usage and housekeeping panel.** Token ledger, context detail and "Clear all" move into one
   collapsed panel at the foot of the sidebar. "Clear all" stops being a prime-position button.
4. **Status details.** The header keeps one status chip (dot + short model name + idle/busy).
   Clicking it discloses backend, window, compaction trigger, slot and queue, which today live
   in hover tooltips that touch users cannot open. On phones the context gauge moves in here.
5. **Long content.** Tables over about 15 rows, code blocks over about 25 lines and long user
   messages collapse to a preview with "Show all N rows/lines".
6. **Banner.** One line ("The model no longer remembers this conversation") with a "Why?"
   disclosure and the "New conversation" action, instead of a 197 px block on phones.

## Conversations sidebar

- **Desktop collapse.** Ctrl+B and a header button collapse the sidebar fully; state persisted.
  Below 1024 px it is always a drawer, with the overlay as a sibling of the `<aside>`, focus
  trap, Esc to close, and `aria-modal`.
- **Search.** A filter box at the top over titles and message text (client-side; the data is
  already in `localStorage`). Ctrl+K focuses it.
- **Rows.** Title gets the full row width (today "Racks with no devic..." truncates at about 17
  characters because tokens and date share the line). Relative time on a second, muted line;
  context tokens move to the row tooltip or the usage panel. A pulsing dot marks the
  conversation whose turn is running.
- **Row menu.** A visible-on-focus, always-visible-on-touch "..." menu: Rename, Pin, Export
  as Markdown, Delete. Rows become buttons (keyboard and screen-reader reachable).
- **Delete.** Replace `confirm()` with an undo toast (5 s) that only then calls
  `DELETE /conversations/{id}`; surface a 409 instead of ignoring it.
- **New conversation.** Do not add an empty "New Conversation" row on every click; create the
  row on first send and reuse an existing empty one.
- **During a turn.** Only switching is blocked (server constraint). Rename, pin and search stay
  usable, and the blocked rows explain why on hover instead of the whole list going dim.
- **Copy.** The cold-prefill hint moves from permanent 11 px grey text to the tooltip of the
  row being switched to.

## Snappier look and feel

- **Layout.** Centred `max-w-3xl` transcript and composer; header reduced to one 56 px row
  (brand, title, status chip); fewer borders, one icon set instead of unicode glyphs and emoji.
- **Composer.** Auto-grow from 1 to about 8 rows, send/stop as an icon button inside the field,
  hint text shown only on focus, draft kept per conversation and restored on a failed send.
- **Empty state.** Four clickable prompt cards that fill and send.
- **Progress.** This model takes minutes per turn, so replace the generic spinner with a live
  line fed by chunks the UI already receives: `Calling netbox_get_objects (dcim.site) · 42 s`.
- **Scrolling.** Follow only within about 70 px of the bottom, detect intent from wheel/touch
  (content growth also fires scroll events), and show a "Jump to latest" button when detached.
- **Rendering.** Re-parse markdown at most once per animation frame while streaming; key
  messages by id, not index; copy button on code blocks; code theme follows light/dark.
- **Message actions.** Copy and Retry (resend the last user message) always visible on touch.
  Edit-and-resend stays out (needs the history-truncation API noted in the first PRP).
- **Theme.** Light / dark / system toggle (Tailwind `darkMode: 'class'`); today it follows the
  OS only.
- **Accessibility.** `role="log"` + polite live region on the transcript, `aria-label` on icon
  buttons, visible focus rings everywhere, 4.5:1 contrast for the 10-11 px grey text (currently
  about 2.5:1), minimum 44 px touch targets.

# NOTES FOR WHOEVER RUNS generate-prp

- Follow the shape of `PRPs/netbox-web-chat.md` (same headings, yaml task list, gates,
  confidence score). Cite `frontend/` file:line for every MODIFY; the line numbers above were
  read on 2026-11-23 at commit `842a36d`.
- Order tasks P0 -> P4 so each package leaves the app working (progressive success). P0 must be
  mergeable on its own.
- Reuse: `ChatInput.vue` already has unused `editMode` props; `useChatSocket.ts` already stores
  `liveContextPct` and the `status` heartbeat (`elapsed_s`, `phase`); `ToolActivity.vue`,
  `TurnFooter.vue` and `TokenLedger.vue` hold the data the turn-activity accordion needs.
- Gate 4 becomes a Playwright MCP pass (it was out of scope in the first PRP; the MCP server is
  now configured for this project) at 390, 768, 1024 and 1440 px, light and dark:
  - drawer opens, a row inside it can be clicked, overlay closes it;
  - sidebar reachable at 768;
  - no horizontal page overflow; transcript at least 60% of viewport height at 390x844;
  - keyboard only: select a conversation, open its menu, send, stop.
- Gates 1-2: `cd frontend && npm run build`; add `vue-tsc --noEmit` as a script if it passes
  cheaply, otherwise leave `typeCheck` off as today. Backend gates are unchanged and must stay
  green (`pytest tests/test_web_*.py`) since `src/web` is untouched.
- Gate 5 (comparability): `git diff --stat` shows changes under `frontend/`, `docs/` and
  `PRPs/` only.
- Finish with a dated note in `docs/development/` plus its index line, and refresh
  `frontend/README.md` and `docs/setup/web-chat.md`.
- Operator decisions (confirmed 2026-11-23):
  1. **One PRP** covering P0-P4. Keep the P0 -> P4 task order so P0 is still mergeable alone.
  2. **Icons: inline SVG components, no dependency.** One `components/icons/` folder (or a
     single `AppIcon.vue` with a name prop); replace the unicode glyphs and emoji.
  3. **`@vueuse/core` is allowed** for storage, resize, event and keyboard helpers
     (`useStorage`, `useResizeObserver`, `useEventListener`, `onKeyStroke`,
     `usePreferredDark`/`useColorMode`). Check before relying on it for the drawer: the focus
     trap is `useFocusTrap` in `@vueuse/integrations` and needs the `focus-trap` package, it is
     not in core. Either add those two or hand-write the trap; say which in the PRP.
  4. **Theme toggle is wanted**: light / dark / system, Tailwind `darkMode: 'class'`, choice
     persisted, no flash of the wrong theme on load.
- Out of scope, explicitly: model picker (`GET /models` exists but switching was excluded in
  the first PRP), per-tool timings (not on the wire), server-side history restore via
  `GET /conversations/{id}/messages`, edit-and-resend, reasoning display, auth, a component
  library or design-system migration, frontend unit-test framework.

## Research sources

- Conversation history and grouping: https://cloudscape.design/patterns/genai/history ,
  https://dev.to/greedy_reader/ai-chat-ui-best-practices-designing-better-llm-interfaces-18jj ,
  https://www.setproduct.com/blog/ai-chat-interface-ui-design
- Collapsed agent steps: https://www.assistant-ui.com/docs/guides/chain-of-thought ,
  https://elements.ai-sdk.dev/components/tool , https://mui.com/x/react-chat/ai-and-agents/reasoning/ ,
  https://jackiecurry.github.io/rad/components/collapsible-agent-steps.html ,
  https://timetobuildbob.github.io/blog/making-long-agent-conversations-scannable
- Composer, starter prompts, message actions: https://aiuxplayground.com/compare/chatgpt-vs-claude-ux ,
  https://aiuxplayground.com/teardowns/compare/design-the-composer ,
  https://www.assistant-ui.com/examples/chatgpt.md ,
  https://intuitionlabs.ai/articles/conversational-ai-ui-comparison-2025
- Sticky-bottom scrolling: https://mui.com/x/react-chat/behavior/scrolling/ ,
  https://www.npmjs.com/package/use-stick-to-bottom ,
  https://medium.com/@disgcfrguy/the-scroll-problem-nobody-talks-about-when-building-ai-chat-interface-987c223cafc0
- Mobile viewport and keyboard: https://ishadeed.com/article/virtual-keyboard-api/ ,
  https://dev.to/franciscomoretti/fix-mobile-keyboard-overlap-with-visualviewport-3a4a
