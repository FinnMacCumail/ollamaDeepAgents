<template>
  <div class="app-container">
    <ConversationSidebar
      ref="sidebarRef"
      :is-open="sidebarOpen"
      @close="sidebarOpen = false"
    />

    <div class="main-content">
      <!-- Header: one row at every width -->
      <header class="chat-header">
        <button
          ref="sidebarToggle"
          type="button"
          class="header-button"
          aria-label="Toggle sidebar"
          :title="`Toggle sidebar (${modKey}+B)`"
          @click="toggleSidebar"
        >
          <AppIcon name="sidebar" />
        </button>

        <BrandLogo class="brand-slot" :size="28" />

        <h1 class="chat-title">{{ activeConversation?.title || 'NetBox Web Chat' }}</h1>

        <StatusChip
          :connection-state="connectionState"
          :context-tokens="gaugeTokens"
          :fallback-model="serverModel"
          @reconnect="handleReconnect"
        />
        <ThemeToggle />
      </header>

      <!-- The model has no memory of this conversation: one line, detail on demand -->
      <div v-if="showMemoryLostBanner" class="memory-banner" role="status">
        <Disclosure class="banner-text" summary-class="banner-summary" :chevron="false">
          <template #summary="{ open }">
            <span>The model no longer remembers this conversation.</span>
            <span class="banner-why">{{ open ? 'Hide' : 'Why?' }}</span>
          </template>
          <p class="banner-detail">
            The backend has no memory of it (it predates persistent storage, or its checkpoint
            database was removed). The transcript below is only in your browser; the model will
            not recall it. Continue in a new conversation.
          </p>
        </Disclosure>
        <button type="button" class="banner-button" @click="handleNewConversation">New conversation</button>
        <button type="button" class="banner-dismiss" aria-label="Dismiss" @click="bannerDismissed = true">
          <AppIcon name="x" class="w-4 h-4" />
        </button>
      </div>

      <main class="chat-main">
        <ChatHistory
          :messages="displayMessages"
          :conversation-id="activeConversationId"
          :is-processing="isProcessing"
          :has-partial="partialEntry !== null"
          :phase="phase"
          :queue-position="queuePosition"
          :elapsed-s="elapsedS"
          :n-ctx="status?.nCtx ?? null"
          :prompts-disabled="!connectionState.connected"
          @prompt="handleSendMessage"
          @retry="handleRetry"
        />

        <ChatInput
          ref="inputRef"
          v-model:draft="draft"
          :disabled="!connectionState.connected"
          :is-processing="isProcessing"
          @send="handleSendMessage"
          @stop="handleStop"
        />
      </main>
    </div>

    <!-- Turn start/end for screen readers. Streamed text is deliberately not a live region. -->
    <p class="sr-only" aria-live="polite">{{ announcement }}</p>

    <ToastHost />
  </div>
</template>

<script setup lang="ts">
// Console helpers (window.dumpConversations, window.seedDemoConversations): development only.
if (import.meta.client && import.meta.dev) {
  import('~/utils/debug')
}

const {
  messages,
  allMessages,
  partialEntry,
  connectionState,
  isProcessing,
  liveContextTokens,
  queuePosition,
  phase,
  elapsedS,
  serverKnowsThread,
  serverModel,
  reconnect,
  sendMessage,
  cancel,
  setActiveThread,
  loadMessages,
  clearMessages
} = useChatSocket()

const {
  activeConversationId,
  activeConversation,
  createConversation,
  updateConversation,
  startNewConversation,
  syncServerUsage,
  syncServerTraces
} = useConversations()

const { status } = useServerStatus()
const ui = useUiState()
const toasts = useToasts()
const { getDraft, setDraft, clearDraft } = useDrafts()

/** Matches Tailwind's `lg` breakpoint: static sidebar at and above, drawer below. */
const DESKTOP_QUERY = '(min-width: 1024px)'

const sidebarOpen = ref(false)
const isLoadingMessages = ref(false)
const bannerDismissed = ref(false)
const announcement = ref('')
const modKey = ref('Ctrl')

const sidebarRef = ref<{ focusSearch: () => void } | null>(null)
const inputRef = ref<{ focus: () => void } | null>(null)

useHead({
  title: 'RTF research — NetBox Web Chat',
  meta: [
    { name: 'description', content: 'RTF research: query NetBox in natural language with a local LLM' }
  ]
})

const displayMessages = computed(() => allMessages.value)

/** Unsent text of the active conversation. */
const draft = computed<string>({
  get: () => getDraft(activeConversationId.value),
  set: (text) => setDraft(activeConversationId.value, text)
})

/** Context value: live during a turn, else the conversation's last known context. */
const gaugeTokens = computed<number | null>(() => {
  if (liveContextTokens.value != null) return liveContextTokens.value
  return activeConversation.value?.usage.contextEnd ?? null
})

const showMemoryLostBanner = computed(() =>
  !bannerDismissed.value &&
  serverKnowsThread.value === false &&
  (activeConversation.value?.messages.length ?? 0) > 0 &&
  !isProcessing.value
)

/**
 * Persist finalised messages into the active conversation.
 * Watches `messages` (not `allMessages`) so the streaming partial is not written
 * to localStorage on every token.
 */
watch(
  () => messages.value,
  (newMessages) => {
    if (isLoadingMessages.value) return
    if (activeConversationId.value && newMessages.length > 0) {
      updateConversation(activeConversationId.value, [...newMessages])
    }
  },
  { deep: true }
)

/**
 * Switch the view when the active conversation changes: load its transcript and
 * tell the server which thread we are on (it answers with `resumed`).
 */
watch(
  () => activeConversationId.value,
  async (newId, oldId) => {
    if (newId === oldId) return
    if (!newId) {
      // "Clear all": nothing is selected; the next send creates a conversation.
      clearMessages()
      setActiveThread(null)
      return
    }
    const conv = activeConversation.value
    if (!conv) return

    bannerDismissed.value = false
    isLoadingMessages.value = true
    if (conv.messages.length > 0) {
      loadMessages(conv.messages)
    } else {
      clearMessages()
    }
    setActiveThread(newId)
    await nextTick()
    isLoadingMessages.value = false
    void backfillTraceLinks(newId)
  }
)

/**
 * Older turns have no trace link (their run id was not minted by this backend).
 * Ask the server for the thread's LangSmith runs and reload the transcript if any matched.
 */
const backfillTraceLinks = async (conversationId: string) => {
  const changed = await syncServerTraces(conversationId)
  if (changed && activeConversationId.value === conversationId && !isProcessing.value) {
    const conv = activeConversation.value
    if (conv) {
      isLoadingMessages.value = true
      loadMessages(conv.messages)
      await nextTick()
      isLoadingMessages.value = false
    }
  }
}

/** When the server confirms it knows the thread, prefer its ledger if it has more turns. */
watch(serverKnowsThread, (known) => {
  if (known === true && activeConversationId.value) {
    syncServerUsage(activeConversationId.value)
  }
})

/** Announce the start and the outcome of each turn to assistive technology. */
watch(isProcessing, (running) => {
  if (running) {
    announcement.value = 'Assistant is working'
    return
  }
  const last = messages.value[messages.value.length - 1]
  const reason = last?.meta?.finishReason
  if (reason === 'cancelled') announcement.value = 'Turn cancelled'
  else if (reason === 'error' || reason === 'disconnected' || reason === 'length') announcement.value = 'Turn failed'
  else announcement.value = 'Answer ready'
})

/**
 * Send a message. The draft is cleared only when the socket accepted it, so a failed send
 * (backend down) leaves the text in the composer.
 */
const handleSendMessage = async (message: string): Promise<boolean> => {
  const draftOwner = activeConversationId.value
  if (!activeConversationId.value) {
    await createConversation()
  }
  const cid = activeConversationId.value
  if (!cid) return false
  if (!sendMessage(message, cid)) {
    toasts.push({ text: isProcessing.value
      ? 'A turn is already running. Wait for it to finish or press Stop.'
      : 'Not sent: no connection to the chat backend.' })
    return false
  }
  bannerDismissed.value = true
  clearDraft(draftOwner)
  clearDraft(cid)
  sidebarOpen.value = false
  return true
}

/** Retry a failed or cancelled turn: resend the question that led to it. */
const handleRetry = (assistantIndex: number) => {
  for (let i = assistantIndex - 1; i >= 0; i--) {
    const m = displayMessages.value[i]
    if (m.role === 'user' && !m.kind) {
      void handleSendMessage(m.content)
      return
    }
  }
}

const handleStop = () => {
  cancel()
}

const handleReconnect = () => {
  reconnect()
}

const handleNewConversation = async () => {
  if (isProcessing.value) return
  await startNewConversation()
  inputRef.value?.focus()
}

/** One control for both layouts: collapse the static sidebar, or open the drawer. */
const toggleSidebar = () => {
  if (window.matchMedia(DESKTOP_QUERY).matches) {
    ui.sidebarCollapsed.value = !ui.sidebarCollapsed.value
  } else {
    sidebarOpen.value = !sidebarOpen.value
  }
}

const focusSearch = async () => {
  if (window.matchMedia(DESKTOP_QUERY).matches) ui.sidebarCollapsed.value = false
  else sidebarOpen.value = true
  await nextTick()
  // The drawer is `visibility: hidden` until its open transition starts.
  requestAnimationFrame(() => sidebarRef.value?.focusSearch())
}

const handleKeyboardShortcuts = (event: KeyboardEvent) => {
  const mod = event.ctrlKey || event.metaKey
  const key = event.key.toLowerCase()

  if (mod && !event.shiftKey && key === 'b') {
    event.preventDefault()
    toggleSidebar()
  } else if (mod && !event.shiftKey && key === 'k') {
    event.preventDefault()
    void focusSearch()
  } else if (mod && event.shiftKey && key === 'o') {
    event.preventDefault()
    void handleNewConversation()
  } else if (event.key === 'Escape') {
    // Menus, popovers, the rename field and the drawer handle their own Esc first.
    if (event.defaultPrevented) return
    if ((event.target as HTMLElement | null)?.tagName === 'INPUT') return
    if (isProcessing.value) handleStop()
  }
}

/** Leaving drawer width with the drawer open would strand its overlay state. */
const closeDrawerOnDesktop = (event: MediaQueryListEvent) => {
  if (event.matches) sidebarOpen.value = false
}

let desktopQuery: MediaQueryList | null = null

onMounted(async () => {
  window.addEventListener('keydown', handleKeyboardShortcuts)
  desktopQuery = window.matchMedia(DESKTOP_QUERY)
  desktopQuery.addEventListener('change', closeDrawerOnDesktop)
  if (/Mac|iPhone|iPad/.test(navigator.platform)) modKey.value = 'Cmd'

  // useConversations sets the active id on its own mount; load it after a tick.
  await nextTick()
  if (activeConversationId.value && activeConversation.value) {
    isLoadingMessages.value = true
    if (activeConversation.value.messages.length > 0) {
      loadMessages(activeConversation.value.messages)
    }
    setActiveThread(activeConversationId.value)
    await nextTick()
    isLoadingMessages.value = false
    void backfillTraceLinks(activeConversationId.value)
  }
})

onUnmounted(() => {
  window.removeEventListener('keydown', handleKeyboardShortcuts)
  desktopQuery?.removeEventListener('change', closeDrawerOnDesktop)
})
</script>

<style scoped>
.app-container {
  @apply flex overflow-hidden bg-white dark:bg-gray-900;
  /* dvh tracks the visible viewport on mobile (browser toolbars); vh is the fallback. */
  height: 100vh;
  height: 100dvh;
}

.main-content {
  @apply flex-1 flex flex-col min-w-0;
}

.chat-header {
  /* Same height as .sidebar-header (see assets/css/main.css --app-header-h). */
  @apply flex items-center gap-2 sm:gap-3 px-2 sm:px-4 flex-shrink-0;
  height: var(--app-header-h);
  padding-right: max(0.5rem, env(safe-area-inset-right));
  @apply bg-white dark:bg-gray-900;
  @apply border-b border-gray-200 dark:border-gray-800;
}

.header-button {
  @apply inline-flex items-center justify-center w-9 h-9 rounded-lg flex-shrink-0;
  @apply text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700;
  @apply coarse:w-11 coarse:h-11;
}

/* Logo mark always; the wordmark only where there is room for the title too. */
.brand-slot {
  @apply flex-shrink-0;
}

.brand-slot :deep(.brand-text) {
  @apply hidden md:flex;
}

.chat-title {
  @apply flex-1 min-w-0 truncate text-base font-semibold;
  @apply text-gray-900 dark:text-gray-100;
}

.memory-banner {
  @apply flex items-start gap-2 px-4 py-1.5 text-sm flex-shrink-0;
  @apply bg-amber-50 dark:bg-amber-900/20 text-amber-900 dark:text-amber-200;
  @apply border-b border-amber-200 dark:border-amber-800;
}

.banner-text {
  @apply flex-1 min-w-0;
}

.memory-banner :deep(.banner-summary) {
  @apply gap-2 py-1 flex-wrap;
}

.banner-why {
  @apply underline font-medium;
}

.banner-detail {
  @apply pb-1.5 text-xs;
}

.banner-button {
  @apply px-3 h-8 rounded bg-amber-600 text-white text-xs font-medium hover:bg-amber-700 whitespace-nowrap flex-shrink-0;
  @apply coarse:h-11;
}

.banner-dismiss {
  @apply inline-flex items-center justify-center w-8 h-8 rounded flex-shrink-0;
  @apply text-amber-700 dark:text-amber-300 hover:bg-amber-100 dark:hover:bg-amber-900/40;
  @apply coarse:w-11 coarse:h-11;
}

.chat-main {
  @apply flex-1 flex flex-col min-h-0;
}
</style>
