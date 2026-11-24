<template>
  <div class="chat-input-container">
    <form class="chat-input-form" @submit.prevent="handleSubmit">
      <div class="input-field" :class="{ 'is-disabled': disabled }">
        <textarea
          ref="textareaRef"
          v-model="draft"
          class="chat-textarea thin-scroll"
          rows="1"
          :disabled="disabled"
          :placeholder="placeholder"
          aria-label="Message"
          @keydown="handleKeyDown"
          @focus="focused = true"
          @blur="focused = false"
        ></textarea>
        <!-- While a turn runs the primary button becomes Stop (cancels the turn). -->
        <button
          v-if="isProcessing"
          type="button"
          class="round-button stop-button"
          aria-label="Stop the running turn"
          title="Stop the running turn. The model will not remember the partial answer."
          @click="emit('stop')"
        >
          <AppIcon name="stop" />
        </button>
        <button
          v-else
          type="submit"
          class="round-button send-button"
          :disabled="!canSend"
          aria-label="Send message"
          title="Send message"
        >
          <AppIcon name="send" />
        </button>
      </div>
      <p class="input-hint" :class="{ visible: hint !== '' }">{{ hint || '\u00a0' }}</p>
    </form>
  </div>
</template>

<script setup lang="ts">
import { useMediaQuery, useTextareaAutosize } from '@vueuse/core'

interface Props {
  disabled?: boolean
  isProcessing?: boolean
  placeholder?: string
}

const props = withDefaults(defineProps<Props>(), {
  disabled: false,
  isProcessing: false,
  placeholder: 'Ask about your NetBox infrastructure...'
})

const emit = defineEmits<{
  /** The parent owns the draft and clears it only once the send succeeded. */
  send: [message: string]
  /** Stop the running turn (server-side cancel). */
  stop: []
}>()

/** Unsent text, owned by the parent (kept per conversation, restored after a failed send). */
const draft = defineModel<string>('draft', { default: '' })

const textareaRef = ref<HTMLTextAreaElement>()
const focused = ref(false)
// On touch keyboards Enter inserts a newline; only the button sends.
const coarsePointer = useMediaQuery('(pointer: coarse)')

// Grows with its content from one row up to the CSS max-height, then scrolls.
useTextareaAutosize({ element: textareaRef, input: draft, styleProp: 'height' })

const canSend = computed(() =>
  !props.disabled && !props.isProcessing && draft.value.trim().length > 0
)

const hint = computed(() => {
  if (props.isProcessing) return 'Turn in progress (local model; this can take minutes). Press Stop or Esc to cancel.'
  if (props.disabled) return 'Not connected to the chat backend.'
  if (focused.value && !coarsePointer.value) return 'Enter to send, Shift+Enter for a new line'
  return ''
})

const handleSubmit = () => {
  if (!canSend.value) return
  emit('send', draft.value.trim())
  nextTick(() => textareaRef.value?.focus())
}

const handleKeyDown = (event: KeyboardEvent) => {
  // An Enter that confirms an IME composition (CJK input) must not send.
  if (event.isComposing || event.keyCode === 229) return
  if (event.key === 'Enter' && !event.shiftKey && !coarsePointer.value) {
    event.preventDefault()
    handleSubmit()
  }
}

const focus = () => textareaRef.value?.focus()
defineExpose({ focus })

onMounted(focus)

// The field is disabled until the socket connects, and a disabled field cannot take focus.
// Focus it once it becomes usable, unless the user has already focused something else.
watch(() => props.disabled, (disabled) => {
  if (!disabled && document.activeElement === document.body) nextTick(focus)
})
</script>

<style scoped>
.chat-input-container {
  @apply px-4 pt-2 bg-white dark:bg-gray-900;
  /* Clear the home indicator on notched phones. */
  padding-bottom: max(0.5rem, env(safe-area-inset-bottom));
}

.chat-input-form {
  @apply mx-auto w-full;
  max-width: var(--chat-col);
}

.input-field {
  @apply flex items-end gap-2 pl-4 pr-2 py-2 rounded-3xl;
  @apply bg-white dark:bg-gray-800 border border-gray-300 dark:border-gray-600 shadow-sm;
  transition: border-color 120ms ease, box-shadow 120ms ease;
}

.input-field:focus-within {
  @apply border-blue-500 dark:border-blue-400 ring-2 ring-blue-500/30;
}

.input-field.is-disabled {
  @apply bg-gray-100 dark:bg-gray-800 opacity-60;
}

.chat-textarea {
  @apply flex-1 min-w-0 py-1.5 bg-transparent resize-none;
  /* 16px keeps iOS from zooming the page on focus. */
  @apply text-base leading-6 text-gray-900 dark:text-gray-100;
  @apply placeholder-gray-500 dark:placeholder-gray-400;
  max-height: 12rem;
  overflow-y: auto;
}

.chat-textarea:focus,
.chat-textarea:focus-visible {
  outline: none;
}

.chat-textarea:disabled {
  @apply cursor-not-allowed;
}

.round-button {
  @apply inline-flex items-center justify-center w-9 h-9 rounded-full flex-shrink-0 text-white;
  @apply coarse:w-11 coarse:h-11;
  transition: background-color 120ms ease;
}

.send-button {
  @apply bg-blue-600 hover:bg-blue-700 active:bg-blue-800;
}

.send-button:disabled {
  @apply bg-gray-300 dark:bg-gray-600 cursor-not-allowed;
}

.stop-button {
  @apply bg-red-600 hover:bg-red-700 active:bg-red-800;
}

.input-hint {
  @apply px-4 pt-1 text-xs text-gray-500 dark:text-gray-400 opacity-0;
  min-height: 1.25rem;
  transition: opacity 120ms ease;
}

.input-hint.visible {
  @apply opacity-100;
}
</style>
