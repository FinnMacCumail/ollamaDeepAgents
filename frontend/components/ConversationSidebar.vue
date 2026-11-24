<script setup lang="ts">
/**
 * Conversations sidebar.
 *
 * Layout: a static column at the `lg` breakpoint and up (collapsible, see
 * assets/css/main.css), a modal drawer below it. Both sides of that switch use Tailwind's
 * `lg:` / `max-lg:` variants: no raw width media queries, so no viewport is left between two
 * rules.
 *
 * The dimming overlay is a SIBLING of the <aside>, never a child: the aside slides with a CSS
 * transform, and a transformed element becomes the containing block for position: fixed
 * descendants, which would shrink a full-screen overlay to the drawer's own box.
 */
import { useMediaQuery } from '@vueuse/core'
import { useFocusTrap } from '@vueuse/integrations/useFocusTrap'
import type { Conversation } from '~/composables/useConversations'
import { groupConversations } from '~/utils/conversationGroups'
import { searchConversations } from '~/utils/conversationSearch'
import { conversationToMarkdown, exportFilename } from '~/utils/exportMarkdown'
import { formatSeconds, formatTokens } from '~/utils/formatters'

const props = defineProps<{
  /** Drawer open (only meaningful below the lg breakpoint). */
  isOpen?: boolean
}>()

const emit = defineEmits<{
  close: []
}>()

/** How long "Undo" stays available before the server thread is deleted. */
const UNDO_MS = 5000
const CLOCK_TICK_MS = 60_000

const {
  conversations,
  activeConversationId,
  activeConversation,
  startNewConversation,
  setActiveConversation,
  renameConversation,
  togglePin,
  removeLocal,
  restoreLocal,
  deleteOnServer,
  clearAllConversations
} = useConversations()

const { isProcessing } = useChatSocket()
const { status } = useServerStatus()
const ui = useUiState()
const toasts = useToasts()

const asideEl = ref<HTMLElement>()
const searchRef = ref<{ focus: () => void } | null>(null)
const creating = ref(false)
const query = ref('')

// Row menus teleport here so they stay inside the drawer's focus trap.
provide('menuTarget', asideEl)

const NEW_CHAT_TOOLTIP =
  'Starts a clean thread - use this when an answer seems to reuse data from an earlier question. ' +
  'The model forgets everything in the current conversation.'

// ---- shared clock for relative times -----------------------------------------
const now = ref(Date.now())
let clock: ReturnType<typeof setInterval> | null = null

// ---- list contents -----------------------------------------------------------
const groups = computed(() => groupConversations(conversations.value, new Date(now.value)))
const hits = computed(() => searchConversations(conversations.value, query.value))
const searching = computed(() => query.value.trim().length > 0)

const isRunning = (c: Conversation) => isProcessing.value && c.id === activeConversationId.value
const isLocked = (c: Conversation) => isProcessing.value && c.id !== activeConversationId.value

// ---- drawer behaviour (below lg) ---------------------------------------------
// Behaviour only: which markup renders never depends on this (it is false during SSR).
const isDrawerViewport = useMediaQuery('(max-width: 1023.98px)')
const drawerActive = computed(() => isDrawerViewport.value && Boolean(props.isOpen))

const { activate, deactivate } = useFocusTrap(asideEl, {
  immediate: false,
  escapeDeactivates: false,
  allowOutsideClick: true,
  fallbackFocus: () => asideEl.value as HTMLElement
})

watch(drawerActive, (active) => {
  if (active) nextTick(() => activate())
  else deactivate()
})

const onAsideKeydown = (event: KeyboardEvent) => {
  if (event.key === 'Escape' && drawerActive.value && !event.defaultPrevented) {
    event.preventDefault()
    emit('close')
  }
}

// ---- actions -----------------------------------------------------------------
const handleNewChat = async () => {
  if (creating.value || isProcessing.value) return
  creating.value = true
  try {
    await startNewConversation()
  } finally {
    creating.value = false
  }
  query.value = ''
  emit('close')
}

/** Blocked while a turn is running so streamed chunks cannot land in a different transcript. */
const handleSelectConversation = (conversationId: string) => {
  if (isProcessing.value) return
  setActiveConversation(conversationId)
  emit('close')
}

const handleExport = (conversationId: string) => {
  const conversation = conversations.value.find(c => c.id === conversationId)
  if (!conversation) return
  const blob = new Blob([conversationToMarkdown(conversation)], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = exportFilename(conversation.title)
  link.click()
  URL.revokeObjectURL(url)
}

/**
 * Delete with undo: the row leaves the list at once, the server thread is deleted only when
 * the undo window closes. A 409 (a turn is running on that thread) puts the row back.
 */
const pendingDeletes = new Map<string, ReturnType<typeof setTimeout>>()

const handleDeleteConversation = (conversationId: string) => {
  const removed = removeLocal(conversationId)
  if (!removed) return

  const commit = async () => {
    pendingDeletes.delete(conversationId)
    const result = await deleteOnServer(conversationId)
    if (result === 'busy') {
      restoreLocal(removed.conversation, removed.index)
      toasts.push({ text: 'A turn is running on that conversation; it was not deleted.' })
    }
    // 'failed' (backend unreachable) keeps the local delete, as before.
  }

  pendingDeletes.set(conversationId, setTimeout(commit, UNDO_MS))
  toasts.push({
    text: 'Conversation deleted',
    actionLabel: 'Undo',
    timeoutMs: UNDO_MS,
    onAction: () => {
      const timer = pendingDeletes.get(conversationId)
      if (timer === undefined) return
      clearTimeout(timer)
      pendingDeletes.delete(conversationId)
      restoreLocal(removed.conversation, removed.index)
    }
  })
}

/** Leaving the page inside the undo window: send the deletes now, they outlive the page. */
const flushPendingDeletes = () => {
  const config = useRuntimeConfig()
  for (const [id, timer] of pendingDeletes) {
    clearTimeout(timer)
    void fetch(`${config.public.apiUrl}/conversations/${id}`, { method: 'DELETE', keepalive: true })
      .catch(() => {})
  }
  pendingDeletes.clear()
}

const handleClearAll = () => {
  // Kept as a blocking confirm: it removes everything and cannot be undone.
  if (confirm('Delete all conversations, here and on the server? This cannot be undone.')) {
    flushPendingDeletes()
    clearAllConversations()
  }
}

const usageSummary = computed(() => {
  const u = activeConversation.value?.usage
  if (!u) return ''
  return `read ${formatTokens(u.promptTokensTotal)} · written ${formatTokens(u.completionTokensTotal)} · ${formatSeconds(u.elapsedSTotal)}`
})

onMounted(() => {
  clock = setInterval(() => { now.value = Date.now() }, CLOCK_TICK_MS)
  window.addEventListener('pagehide', flushPendingDeletes)
})

onUnmounted(() => {
  if (clock) clearInterval(clock)
  window.removeEventListener('pagehide', flushPendingDeletes)
  deactivate()
})

defineExpose({ focusSearch: () => searchRef.value?.focus() })
</script>

<template>
  <Transition name="overlay">
    <div v-if="isOpen" class="drawer-overlay" aria-hidden="true" @click="emit('close')" />
  </Transition>

  <aside
    ref="asideEl"
    class="conversation-sidebar"
    :class="{ open: isOpen }"
    tabindex="-1"
    :role="drawerActive ? 'dialog' : undefined"
    :aria-modal="drawerActive ? 'true' : undefined"
    aria-label="Conversations"
    @keydown="onAsideKeydown"
  >
    <div class="sidebar-header">
      <h2 class="sidebar-title">Conversations</h2>
      <button type="button" class="drawer-close" aria-label="Close sidebar" @click="emit('close')">
        <AppIcon name="x" />
      </button>
    </div>

    <button
      type="button"
      class="new-chat-button"
      :disabled="creating || isProcessing"
      :title="isProcessing ? 'Wait for the running turn to finish (or press Stop)' : NEW_CHAT_TOOLTIP"
      @click="handleNewChat"
    >
      <AppIcon name="plus" />
      {{ creating ? 'Creating...' : 'New conversation' }}
    </button>

    <SidebarSearch ref="searchRef" v-model="query" />

    <nav class="conversation-list thin-scroll" aria-label="Conversations">
      <p v-if="conversations.length === 0" class="list-note">No conversations yet.</p>

      <!-- Search results: flat, with the matching text under each title -->
      <template v-else-if="searching">
        <p v-if="hits.length === 0" class="list-note">No matches for "{{ query.trim() }}".</p>
        <ConversationItem
          v-for="hit in hits"
          :key="hit.conversation.id"
          :conversation="hit.conversation"
          :is-active="hit.conversation.id === activeConversationId"
          :is-running="isRunning(hit.conversation)"
          :locked="isLocked(hit.conversation)"
          :now="now"
          :snippet="hit.snippet"
          @select="handleSelectConversation"
          @rename="renameConversation"
          @delete="handleDeleteConversation"
          @pin="togglePin"
          @export="handleExport"
        />
      </template>

      <!-- Recency groups, each collapsible -->
      <template v-else>
        <Disclosure
          v-for="group in groups"
          :key="group.key"
          class="date-group"
          summary-class="group-summary"
          :lazy="false"
          :open="!ui.isGroupClosed(group.key)"
          @update:open="(open: boolean) => ui.setGroupClosed(group.key, !open)"
        >
          <template #summary>
            <span class="group-label">{{ group.label }}</span>
            <span class="group-count">{{ group.items.length }}</span>
          </template>
          <div class="group-items">
            <ConversationItem
              v-for="conversation in group.items"
              :key="conversation.id"
              :conversation="conversation"
              :is-active="conversation.id === activeConversationId"
              :is-running="isRunning(conversation)"
              :locked="isLocked(conversation)"
              :now="now"
              @select="handleSelectConversation"
              @rename="renameConversation"
              @delete="handleDeleteConversation"
              @pin="togglePin"
              @export="handleExport"
            />
          </div>
        </Disclosure>
      </template>
    </nav>

    <!-- Usage for the open conversation, and housekeeping -->
    <Disclosure
      v-if="conversations.length > 0"
      v-model:open="ui.usageOpen.value"
      class="usage-panel"
      summary-class="usage-summary"
    >
      <template #summary="{ open: usageOpen }">
        <span class="usage-title">Usage</span>
        <!-- The one-line digest stands in for the panel while it is closed. -->
        <span v-if="!usageOpen" class="usage-line">{{ usageSummary }}</span>
      </template>
      <div class="usage-body thin-scroll">
        <TokenLedger
          v-if="activeConversation"
          :usage="activeConversation.usage"
          :messages="activeConversation.messages"
          :n-ctx="status?.nCtx ?? null"
        />
        <button type="button" class="clear-all-button" @click="handleClearAll">
          <AppIcon name="trash" class="w-4 h-4" />
          Clear all conversations
        </button>
      </div>
    </Disclosure>
  </aside>
</template>

<style scoped>
.drawer-overlay {
  @apply fixed inset-0 z-30 bg-black/50 lg:hidden;
}

.conversation-sidebar {
  @apply flex flex-col h-full w-72 flex-shrink-0;
  @apply bg-gray-50 dark:bg-gray-950;
  @apply border-r border-gray-200 dark:border-gray-800;
  padding-left: env(safe-area-inset-left);
  /* Closing: visibility flips only after the slide-out has finished. */
  transition: transform 200ms ease, margin-left 150ms ease, visibility 0s linear 200ms;
  /* Below lg: an off-canvas drawer. `invisible` keeps the closed drawer out of the tab order. */
  @apply max-lg:fixed max-lg:inset-y-0 max-lg:left-0 max-lg:z-40 max-lg:shadow-xl;
  @apply max-lg:-translate-x-full max-lg:invisible;
}

.conversation-sidebar.open {
  @apply max-lg:translate-x-0 max-lg:visible;
  /* Opening: visible at once. A transitioned visibility is still `hidden` on the first frame,
     and the focus trap cannot move focus into a hidden drawer. */
  transition: transform 200ms ease, margin-left 150ms ease, visibility 0s;
}

.conversation-sidebar:focus {
  @apply outline-none;
}

.sidebar-header {
  /* Same height as .chat-header (see assets/css/main.css --app-header-h). */
  @apply flex items-center justify-between flex-shrink-0 px-4;
  min-height: var(--app-header-h);
}

.sidebar-title {
  @apply text-base font-semibold text-gray-900 dark:text-gray-100;
}

.drawer-close {
  @apply inline-flex items-center justify-center w-9 h-9 rounded-lg lg:hidden;
  @apply text-gray-600 dark:text-gray-300 hover:bg-gray-200 dark:hover:bg-gray-800;
  @apply coarse:w-11 coarse:h-11;
}

.new-chat-button {
  @apply flex items-center justify-center gap-2 mx-3 px-4 h-10 flex-shrink-0;
  @apply bg-blue-600 hover:bg-blue-700 active:bg-blue-800;
  @apply text-white font-medium text-sm rounded-lg;
  @apply coarse:h-11;
  transition: background-color 120ms ease;
}

.new-chat-button:disabled {
  @apply bg-gray-400 dark:bg-gray-600 cursor-not-allowed;
}

.conversation-list {
  @apply flex-1 min-h-0 overflow-y-auto px-2 py-3 space-y-2;
}

.list-note {
  @apply px-3 py-6 text-sm text-center text-gray-600 dark:text-gray-400;
}

.conversation-list :deep(.group-summary) {
  @apply px-3 py-1 rounded-md text-xs font-semibold uppercase tracking-wide;
  @apply text-gray-500 dark:text-gray-400 hover:text-gray-800 dark:hover:text-gray-200;
  @apply coarse:py-2.5;
}

.group-label {
  @apply flex-1;
}

.group-count {
  @apply font-mono font-normal;
}

.group-items {
  @apply pt-0.5 space-y-0.5;
}

.usage-panel {
  @apply flex-shrink-0 border-t border-gray-200 dark:border-gray-800;
}

.usage-panel :deep(.usage-summary) {
  @apply px-4 py-2.5 gap-2 text-xs text-gray-600 dark:text-gray-300;
  @apply hover:bg-gray-100 dark:hover:bg-gray-900;
  @apply coarse:py-3.5;
}

.usage-title {
  @apply font-semibold;
}

.usage-line {
  @apply flex-1 min-w-0 truncate text-right font-mono text-gray-500 dark:text-gray-400;
}

.usage-body {
  @apply max-h-[45vh] overflow-y-auto;
}

.clear-all-button {
  @apply flex items-center justify-center gap-2 mx-4 mb-3 px-3 h-9 rounded-lg text-sm;
  width: calc(100% - 2rem);
  @apply text-gray-600 dark:text-gray-400 border border-gray-200 dark:border-gray-700;
  @apply hover:text-red-600 dark:hover:text-red-400 hover:border-red-300 dark:hover:border-red-800;
  @apply coarse:h-11;
}

.overlay-enter-active, .overlay-leave-active {
  transition: opacity 200ms ease;
}

.overlay-enter-from, .overlay-leave-to {
  opacity: 0;
}
</style>
