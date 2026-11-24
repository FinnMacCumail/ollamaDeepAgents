<template>
  <div class="chat-history-frame">
    <div
      ref="container"
      class="chat-history thin-scroll"
      role="log"
      aria-label="Conversation"
      tabindex="-1"
    >
      <div ref="content" class="chat-column">
        <!-- Empty state: starter prompts that send on click -->
        <div v-if="messages.length === 0 && !isProcessing" class="empty-state">
          <h2 class="empty-title">Ask about your NetBox</h2>
          <p class="empty-description">
            Sites, devices, racks, prefixes, VLANs, circuits: ask in plain language.
          </p>
          <ul class="prompt-grid" aria-label="Example questions">
            <li v-for="prompt in STARTER_PROMPTS" :key="prompt">
              <button
                type="button"
                class="prompt-card"
                :disabled="promptsDisabled"
                @click="emit('prompt', prompt)"
              >
                {{ prompt }}
              </button>
            </li>
          </ul>
        </div>

        <!-- Messages -->
        <div v-else class="messages-container">
          <!-- Keyed by conversation + position: the in-flight bubble and the finished message
               share a position, so an opened panel survives the end of the turn, and nothing
               leaks into the same position of another conversation. -->
          <template v-for="(message, index) in messages" :key="`${conversationId ?? 'none'}:${index}`">
            <CompactionDivider
              v-if="message.kind === 'compaction'"
              :before-tokens="message.compaction?.beforeTokens ?? 0"
              :after-tokens="message.compaction?.afterTokens ?? 0"
            />
            <ChatMessage
              v-else
              :message="message"
              :is-streaming="isLive(index)"
              :n-ctx="nCtx"
              :can-retry="index === retryIndex"
              @retry="emit('retry', index)"
            />
          </template>

          <TurnProgress
            v-if="isProcessing"
            :phase="phase"
            :queue-position="queuePosition"
            :elapsed-s="elapsedS"
            :tool-calls="liveMessage?.toolCalls ?? []"
            :has-text="Boolean(liveMessage?.content)"
          />
        </div>
      </div>
    </div>

    <Transition name="fade">
      <button
        v-if="!pinned && messages.length > 0"
        type="button"
        class="jump-button"
        aria-label="Jump to latest"
        title="Jump to latest"
        @click="jumpToLatest"
      >
        <AppIcon name="arrow-down" />
      </button>
    </Transition>
  </div>
</template>

<script setup lang="ts">
import type { ChatMessage } from '~/types/chat'
import { STARTER_PROMPTS } from '~/utils/starterPrompts'

interface Props {
  messages: ChatMessage[]
  /** Active conversation id; part of each row's key. */
  conversationId?: string | null
  isProcessing?: boolean
  /** True once the in-flight bubble exists (text or tool activity). */
  hasPartial?: boolean
  phase?: 'idle' | 'queued' | 'running'
  queuePosition?: number | null
  elapsedS?: number
  nCtx?: number | null
  /** Starter prompts cannot be sent (no connection). */
  promptsDisabled?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  conversationId: null,
  isProcessing: false,
  hasPartial: false,
  phase: 'idle',
  queuePosition: null,
  elapsedS: 0,
  nCtx: null,
  promptsDisabled: false
})

const emit = defineEmits<{
  prompt: [text: string]
  /** Retry the turn whose assistant message sits at this index. */
  retry: [index: number]
}>()

const RETRYABLE = ['error', 'cancelled', 'disconnected', 'length']

const container = ref<HTMLElement>()
const content = ref<HTMLElement>()
const { pinned, pin, jumpToLatest } = useStickToBottom(container, content)

/** The in-flight assistant bubble is always the last entry while a partial exists. */
const isLive = (index: number) =>
  props.isProcessing && props.hasPartial && index === props.messages.length - 1

const liveMessage = computed(() =>
  props.isProcessing && props.hasPartial ? props.messages[props.messages.length - 1] : null
)

/** Offer Retry only on the last message, and only when its turn failed or was cancelled. */
const retryIndex = computed(() => {
  if (props.isProcessing) return -1
  const last = props.messages.length - 1
  const message = props.messages[last]
  if (!message || message.role !== 'assistant' || message.kind) return -1
  return RETRYABLE.includes(message.meta?.finishReason ?? '') ? last : -1
})

// Sending a message and switching conversation both mean "show me the latest".
watch(() => props.conversationId, pin)
watch(() => props.messages.length, (length, previous) => {
  const last = props.messages[length - 1]
  if (length > (previous ?? 0) && last?.role === 'user') pin()
})

onMounted(pin)
</script>

<style scoped>
.chat-history-frame {
  @apply relative flex-1 min-h-0;
}

.chat-history {
  @apply h-full overflow-y-auto bg-white dark:bg-gray-900;
}

.chat-history:focus {
  @apply outline-none;
}

.chat-column {
  @apply mx-auto w-full px-4 py-6;
  max-width: var(--chat-col);
}

/* Empty state */
.empty-state {
  @apply flex flex-col items-center text-center pt-[12vh];
}

.empty-title {
  @apply text-2xl font-semibold text-gray-900 dark:text-gray-100 mb-2;
}

.empty-description {
  @apply text-gray-600 dark:text-gray-400 mb-6;
}

.prompt-grid {
  @apply grid grid-cols-1 sm:grid-cols-2 gap-3 w-full max-w-xl;
}

.prompt-card {
  @apply w-full h-full px-4 py-3 rounded-xl text-left text-sm;
  @apply border border-gray-200 dark:border-gray-700;
  @apply text-gray-700 dark:text-gray-200;
  @apply hover:bg-gray-50 dark:hover:bg-gray-800 hover:border-gray-300 dark:hover:border-gray-600;
  transition: background-color 120ms ease, border-color 120ms ease;
}

.prompt-card:disabled {
  @apply opacity-50 cursor-not-allowed;
}

.jump-button {
  @apply absolute bottom-3 left-1/2 -translate-x-1/2 z-10;
  @apply inline-flex items-center justify-center w-10 h-10 rounded-full shadow-md;
  @apply bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-600;
  @apply text-gray-700 dark:text-gray-200 hover:bg-gray-50 dark:hover:bg-gray-700;
  @apply coarse:w-11 coarse:h-11;
}

.fade-enter-active, .fade-leave-active {
  transition: opacity 150ms ease;
}

.fade-enter-from, .fade-leave-to {
  opacity: 0;
}
</style>
