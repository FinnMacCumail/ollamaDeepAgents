# NetBox Web Chat - frontend

Nuxt 3 chat UI for the NetBox DeepAgents query system, talking to the FastAPI backend in
`src/web/` over a WebSocket. Ported from the `claude-agentic-sdk` frontend; the agent behind it
is the local llama.cpp-served Qwen3.8-Flash-Next, so turns take tens of seconds to minutes and the
UI is built around streaming, tool activity, cancellation and token/context accounting.

## Run

```bash
npm install
cp .env.example .env      # defaults: backend ws://localhost:8010, UI on 3010
npm run dev               # http://localhost:3010
```

The backend must be up first: `./venv/bin/python -m src.web` from the repo root (see
`docs/setup/web-chat.md`).

## What the UI shows

- **Header (one row):** sidebar toggle, brand, conversation title, a status chip (connection,
  model, idle/busy, queue, context % once it passes 50 %) that opens a panel with the detail,
  and a light / dark / system theme toggle.
- **Sidebar:** static and collapsible at 1024 px and up, a modal drawer below that. Search over
  titles and message text, groups by recency (Pinned, Today, Yesterday, Previous 7 days,
  Previous 30 days, then by month), a "..." menu per row (Rename, Pin, Export as Markdown,
  Delete with a 5 s Undo), and a Usage panel with the per-conversation token ledger.
- **Transcript:** a centred reading column. User messages are right-aligned bubbles; assistant
  answers are plain markdown. Above each answer one collapsed line (`3 NetBox calls · 1 error ·
  1m 14s`) opens to the tool steps (arguments + result preview) and the per-call usage table.
  Below it: elapsed, context %, trace link, Copy, and Retry on failed or cancelled turns.
  Tables over 15 rows and code blocks over 25 lines start clamped with a "Show all" button.
- **During a turn:** a live line (`Calling netbox_get_objects (dcim.site) · 42 s`). The view
  follows new text only while you are at the bottom; "Jump to latest" appears when you scroll up.
- **Composer:** grows with its text, send/stop button inside the field, draft kept per
  conversation and left in place if a send fails.
- "Context compacted" divider in the transcript when the middleware summarises.

### Keyboard

| Keys | Action |
|---|---|
| Enter / Shift+Enter | send / new line (on touch keyboards Enter is a new line) |
| Esc | stop the running turn (closes an open menu, panel or drawer first) |
| Ctrl/Cmd+B | collapse or open the sidebar |
| Ctrl/Cmd+K | search conversations |
| Ctrl/Cmd+Shift+O | new conversation |

## Protocol (see `types/chat.ts` and `src/web/models.py`)

Client -> server:
```json
{"type": "message", "conversation_id": "<thread id>", "message": "..."}
{"type": "cancel"}
{"type": "new_conversation"}
{"type": "resume", "conversation_id": "<thread id>"}
```

Server -> client chunks: `{type, content, completed, metadata}` with `type` in
`connected, resumed, queued, status, text, tool_use, tool_result, usage, context_compacted,
done, error, cancelled, reset_complete`. `text` chunks are deltas.

## Layout

```
frontend/
├── components/   AppIcon AppMenu Disclosure ToastHost ThemeToggle StatusChip      (shared pieces)
│                 ConversationSidebar ConversationItem SidebarSearch TokenLedger   (sidebar)
│                 ChatHistory ChatMessage TurnActivity TurnProgress ChatInput      (chat)
│                 CompactionDivider BrandLogo LoadingSpinner
├── composables/  useChatSocket (singleton socket)  useConversations (localStorage)
│                 useServerStatus (/status poll)  useUiState  useDrafts  useToasts
│                 useStickToBottom
├── pages/index.vue
├── types/chat.ts
├── utils/        formatters.ts  storage.ts  debug.ts  starterPrompts.ts
│                 conversationGroups.ts  conversationSearch.ts  toolSummary.ts
│                 exportMarkdown.ts                              (pure; unit-tested)
├── tests/        node:test files for the pure utils (`npm test`)
└── tailwind.config.ts   darkMode 'class', `coarse:` variant for touch devices
```

Conventions worth knowing before changing the UI:

- Every expand/collapse uses `Disclosure.vue` (a real button with `aria-expanded`).
- One breakpoint, Tailwind's `lg` (1024 px), via `lg:` / `max-lg:` only. No raw width media
  queries.
- The drawer's overlay is a sibling of the `<aside>`, never a child (a transformed parent
  would shrink a `position: fixed` overlay to its own box).
- Icons are inline SVG in `AppIcon.vue`; add a path there rather than a dependency.

## Build and test

```bash
npm run build
npm test          # pure-util tests with Node's built-in runner; no browser, no backend
```

In development, `window.seedDemoConversations()` in the browser console fills the sidebar with
12 demo conversations (tables, code, tool calls) for UI work. The server does not know those
threads, so the "no longer remembers" banner on them is expected.

## Browser storage

| Key | Holds |
|---|---|
| `netbox-web-chat-conversations` | transcripts, usage, `pinned` |
| `netbox-web-chat-ui` | sidebar collapsed, closed groups, usage panel |
| `netbox-web-chat-theme` | `auto`, `light` or `dark` |
| `netbox-web-chat-drafts` | unsent composer text per conversation |

The model's memory of a conversation lives on the backend (SQLite checkpoints, see
`docs/setup/web-chat.md`). Transcripts live only in this browser: another browser or cleared
site data starts with an empty sidebar.
