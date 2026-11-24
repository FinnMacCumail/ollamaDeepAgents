<script setup lang="ts">
/**
 * One conversation row in the sidebar: a button that selects it (title, then a muted line
 * with the time) and a "..." menu with Rename, Pin, Export and Delete.
 */
import type { Conversation } from '~/composables/useConversations'
import type { MenuItem } from './AppMenu.vue'
import { relativeTime } from '~/utils/conversationGroups'
import { formatTokens } from '~/utils/formatters'

const props = withDefaults(defineProps<{
  conversation: Conversation
  isActive: boolean
  /** This conversation's turn is in flight. */
  isRunning?: boolean
  /** Another conversation's turn is running, so this one cannot be opened yet. */
  locked?: boolean
  /** Shared clock (ms) so relative times age without one timer per row. */
  now: number
  /** Search-result text to show under the title instead of the time. */
  snippet?: string
}>(), { isRunning: false, locked: false, snippet: '' })

const emit = defineEmits<{
  select: [conversationId: string]
  rename: [conversationId: string, newTitle: string]
  delete: [conversationId: string]
  pin: [conversationId: string]
  export: [conversationId: string]
}>()

const isEditing = ref(false)
const editTitle = ref('')
const titleInput = ref<HTMLInputElement | null>(null)

const timeLabel = computed(() => relativeTime(props.conversation.updatedAt, props.now))

const tooltip = computed(() => {
  if (props.locked) return 'Wait for the running turn to finish (or press Stop)'
  const lines = [props.conversation.title]
  if (props.conversation.usage?.turns) {
    lines.push(`Context after the last turn: ${formatTokens(props.conversation.usage.contextEnd)} tokens`)
  }
  if (!props.isActive) lines.push('Switching conversations makes the next turn pay a cold prompt prefill.')
  return lines.join('\n')
})

const menuItems = computed<MenuItem[]>(() => [
  { key: 'rename', label: 'Rename', icon: 'pencil' },
  { key: 'pin', label: props.conversation.pinned ? 'Unpin' : 'Pin', icon: 'pin' },
  { key: 'export', label: 'Export as Markdown', icon: 'download' },
  {
    key: 'delete',
    label: 'Delete',
    icon: 'trash',
    danger: true,
    disabled: props.isRunning,
    title: props.isRunning ? 'A turn is running on this conversation' : undefined
  }
])

const startEditing = () => {
  editTitle.value = props.conversation.title
  isEditing.value = true
  nextTick(() => {
    titleInput.value?.focus()
    titleInput.value?.select()
  })
}

const saveEdit = () => {
  if (!isEditing.value) return
  const newTitle = editTitle.value.trim()
  if (newTitle && newTitle !== props.conversation.title) {
    emit('rename', props.conversation.id, newTitle)
  }
  isEditing.value = false
}

const cancelEdit = () => {
  isEditing.value = false
  editTitle.value = ''
}

const handleKeyDown = (event: KeyboardEvent) => {
  if (event.key === 'Enter') {
    event.preventDefault()
    saveEdit()
  } else if (event.key === 'Escape') {
    // Cancels the rename only; must not reach the page-level Esc (stop the turn).
    event.preventDefault()
    event.stopPropagation()
    cancelEdit()
  }
}

const onMenu = (key: string) => {
  const id = props.conversation.id
  if (key === 'rename') startEditing()
  else if (key === 'pin') emit('pin', id)
  else if (key === 'export') emit('export', id)
  else if (key === 'delete') emit('delete', id)
}
</script>

<template>
  <div class="conversation-item group" :class="{ active: isActive, locked }">
    <input
      v-if="isEditing"
      ref="titleInput"
      v-model="editTitle"
      type="text"
      class="conversation-title-input"
      aria-label="Conversation title"
      @keydown="handleKeyDown"
      @blur="saveEdit"
    />
    <template v-else>
      <button
        type="button"
        class="row-main"
        :aria-current="isActive ? 'true' : undefined"
        :aria-disabled="locked ? 'true' : undefined"
        :title="tooltip"
        @click="emit('select', conversation.id)"
      >
        <span class="title-text">{{ conversation.title }}</span>
        <span class="row-meta">
          <template v-if="snippet">{{ snippet }}</template>
          <template v-else>
            <span v-if="isRunning" class="running"><span class="running-dot" />running</span>
            <AppIcon v-if="conversation.pinned" name="pin" class="pin-mark" />
            <span>{{ timeLabel }}</span>
          </template>
        </span>
      </button>
      <AppMenu
        class="row-menu"
        :label="`Actions for ${conversation.title}`"
        :items="menuItems"
        @select="onMenu"
      />
    </template>
  </div>
</template>

<style scoped>
.conversation-item {
  @apply relative flex items-center gap-1 pr-1 rounded-lg;
  @apply text-gray-700 dark:text-gray-300;
  @apply hover:bg-gray-100 dark:hover:bg-gray-800;
  transition: background-color 120ms ease;
}

.conversation-item.active {
  @apply bg-blue-50 dark:bg-blue-900/30 text-blue-900 dark:text-blue-100;
}

.conversation-item.locked .row-main {
  @apply opacity-50 cursor-not-allowed;
}

.row-main {
  @apply flex-1 min-w-0 flex flex-col items-start gap-0.5 px-3 py-2 rounded-lg text-left;
  @apply coarse:py-2.5;
}

.title-text {
  @apply w-full truncate text-sm;
}

.active .title-text {
  @apply font-medium;
}

.row-meta {
  @apply w-full flex items-center gap-1.5 truncate text-xs text-gray-500 dark:text-gray-400;
}

.running {
  @apply inline-flex items-center gap-1 text-amber-700 dark:text-amber-300;
}

.running-dot {
  @apply w-1.5 h-1.5 rounded-full bg-amber-500;
  animation: softPulse 1.4s ease-in-out infinite;
}

.pin-mark {
  @apply w-3 h-3;
}

/* Revealed on hover and keyboard focus; always visible on touch and while its menu is open. */
.row-menu {
  @apply opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 coarse:opacity-100;
  transition: opacity 120ms ease;
}

.conversation-item:has([aria-expanded='true']) .row-menu {
  @apply opacity-100;
}

.conversation-title-input {
  @apply w-full mx-1 my-1 px-2 py-1.5 text-sm rounded;
  @apply bg-white dark:bg-gray-700 text-gray-900 dark:text-gray-100;
  @apply border border-blue-500;
}

@keyframes softPulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.45; }
}
</style>
