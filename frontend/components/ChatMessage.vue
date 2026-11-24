<template>
  <div class="chat-message group" :class="messageClass" :aria-busy="isStreaming ? 'true' : undefined">
    <!-- User: right-aligned bubble, text kept exactly as typed (line breaks included). -->
    <template v-if="isUser">
      <div class="user-bubble" :title="formattedTime">{{ message.content }}</div>
      <div class="user-meta">
        <span v-if="message.rolledBack" class="rolled-back-note">Not in the model's memory (this turn was rolled back)</span>
        <button
          type="button"
          class="icon-action hover-action"
          :aria-label="copySuccess ? 'Copied' : 'Copy message'"
          :title="copySuccess ? 'Copied' : 'Copy message'"
          @click="handleCopy"
        >
          <AppIcon :name="copySuccess ? 'check' : 'copy'" class="w-4 h-4" />
        </button>
      </div>
    </template>

    <!-- System notice -->
    <template v-else-if="message.kind === 'notice'">
      <div class="message-content" v-html="formattedContent"></div>
    </template>

    <!-- Assistant: activity (collapsed), the answer, then a one-line footer. -->
    <template v-else>
      <TurnActivity
        v-if="hasActivity"
        :tool-calls="message.toolCalls ?? []"
        :meta="message.meta"
        :is-streaming="isStreaming"
        :has-text="Boolean(message.content)"
      />

      <div v-if="message.content" ref="contentEl" class="message-content" v-html="formattedContent"></div>

      <p v-if="isLength && message.meta" class="warning-text">
        The model spent its whole output budget on reasoning and produced no visible answer
        ({{ formatTokens(message.meta.usage.completionTokensTotal) }} tokens written,
        {{ message.meta.chars }} characters shown).
      </p>

      <div v-if="!isStreaming" class="message-footer">
        <span class="footer-stats" :title="formattedTime">
          <template v-if="message.meta">
            <span>{{ formatSeconds(message.meta.elapsedS) }}</span>
            <span v-if="ctxPct !== null">· ctx {{ ctxPct }}%</span>
            <span v-if="message.meta.usage.compacted" class="badge badge-compacted">compacted</span>
            <span v-if="message.meta.cancelled" class="badge badge-cancelled">cancelled</span>
            <span v-if="isLength" class="badge badge-warning">output budget hit</span>
            <a
              v-if="message.meta.traceUrl"
              class="trace-link"
              :href="message.meta.traceUrl"
              target="_blank"
              rel="noopener noreferrer"
              title="Open this turn's LangSmith trace in a new tab"
            >· trace <AppIcon name="external" class="w-3 h-3" /></a>
          </template>
          <span v-else>{{ formattedTime }}</span>
        </span>
        <span class="footer-actions">
          <button
            type="button"
            class="icon-action"
            :aria-label="copySuccess ? 'Copied' : 'Copy answer'"
            :title="copySuccess ? 'Copied' : 'Copy answer'"
            @click="handleCopy"
          >
            <AppIcon :name="copySuccess ? 'check' : 'copy'" class="w-4 h-4" />
          </button>
          <button
            v-if="canRetry"
            type="button"
            class="retry-action"
            title="Send the same question again"
            @click="emit('retry')"
          >
            <AppIcon name="refresh" class="w-4 h-4" /> Retry
          </button>
        </span>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { refThrottled } from '@vueuse/core'
import type { ChatMessage } from '~/types/chat'
import { formatTime, formatMarkdown, formatSeconds, formatTokens } from '~/utils/formatters'

interface Props {
  message: ChatMessage
  /** True for the in-flight assistant bubble. */
  isStreaming?: boolean
  /** Server context window, for the footer's ctx percentage. */
  nCtx?: number | null
  /** Offer "Retry" (set by the parent for a failed or cancelled last turn). */
  canRetry?: boolean
}

const props = withDefaults(defineProps<Props>(), { isStreaming: false, nCtx: null, canRetry: false })
const emit = defineEmits<{ retry: [] }>()

/** Long tables and code blocks start clamped; see applyClamps(). */
const TABLE_ROW_LIMIT = 15
const CODE_LINE_LIMIT = 25
/** While streaming, re-parse markdown at most this often (every token would re-parse it all). */
const STREAM_RENDER_MS = 80

const copySuccess = ref(false)
const contentEl = ref<HTMLElement>()

const isUser = computed(() => props.message.role === 'user' && !props.message.kind)
const isLength = computed(() => props.message.meta?.finishReason === 'length')

const messageClass = computed(() => ({
  'user-message': isUser.value,
  'assistant-message': props.message.role === 'assistant' && !props.message.kind,
  'notice-message': props.message.kind === 'notice',
  'rolled-back': Boolean(props.message.rolledBack)
}))

const hasActivity = computed(() =>
  Boolean(props.message.toolCalls?.length || props.message.meta?.usage?.calls?.length)
)

const formattedTime = computed(() => formatTime(props.message.timestamp))

const ctxPct = computed(() => {
  const end = props.message.meta?.usage?.contextEnd
  if (!props.nCtx || end == null) return null
  return Math.round((end / props.nCtx) * 1000) / 10
})

const liveContent = computed(() => props.message.content)
const throttledContent = refThrottled(liveContent, STREAM_RENDER_MS, true, true)

const formattedContent = computed(() =>
  formatMarkdown(props.isStreaming ? throttledContent.value : props.message.content)
)

const handleCopy = async () => {
  try {
    await navigator.clipboard.writeText(props.message.content)
    copySuccess.value = true
    setTimeout(() => { copySuccess.value = false }, 2000)
  } catch (error) {
    console.error('Failed to copy message:', error)
  }
}

/**
 * Clamp long tables and code blocks in a finished answer and add a "Show all N rows/lines"
 * button under each. Works on the rendered DOM (the HTML string has already been sanitised);
 * skipped while streaming because v-html replaces the nodes on every update.
 */
const applyClamps = () => {
  const root = contentEl.value
  if (!root || props.isStreaming) return
  root.querySelectorAll<HTMLElement>('.table-wrapper, pre').forEach((el, i) => {
    if (el.dataset.clampChecked) return
    el.dataset.clampChecked = '1'
    const isCode = el.matches('pre')
    const count = isCode
      ? (el.textContent ?? '').replace(/\n$/, '').split('\n').length
      : el.querySelectorAll('tbody tr').length
    if (count <= (isCode ? CODE_LINE_LIMIT : TABLE_ROW_LIMIT)) return

    const closedLabel = `Show all ${count} ${isCode ? 'lines' : 'rows'}`
    el.id = el.id || `clamp-${Math.random().toString(36).slice(2, 9)}-${i}`
    el.classList.add('clamped')
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'clamp-toggle'
    button.textContent = closedLabel
    button.setAttribute('aria-expanded', 'false')
    button.setAttribute('aria-controls', el.id)
    button.addEventListener('click', () => {
      const expanded = !el.classList.toggle('clamped')
      button.setAttribute('aria-expanded', String(expanded))
      button.textContent = expanded ? 'Show less' : closedLabel
    })
    el.insertAdjacentElement('afterend', button)
  })
}

onMounted(applyClamps)
watch([() => props.isStreaming, formattedContent], () => nextTick(applyClamps))
</script>

<style scoped>
.chat-message {
  @apply relative mb-5;
}

/* ---- user ---- */
.user-message {
  @apply flex flex-col items-end mb-2;
}

.user-bubble {
  @apply max-w-[85%] px-4 py-2.5 rounded-2xl rounded-br-md;
  @apply bg-blue-600 text-white dark:bg-blue-700;
  @apply whitespace-pre-wrap break-words;
}

.rolled-back .user-bubble {
  @apply opacity-60;
}

.user-meta {
  @apply flex items-center gap-2 mt-0.5 min-h-[1.75rem];
}

.rolled-back-note {
  @apply text-xs text-gray-500 dark:text-gray-400;
}

/* ---- notice ---- */
.notice-message {
  @apply pl-3 py-1 text-sm border-l-4 border-amber-400 dark:border-amber-600;
  @apply text-amber-900 dark:text-amber-200;
}

/* ---- footer ---- */
.message-footer {
  @apply flex items-center justify-between gap-3 mt-2 min-h-[1.75rem];
  @apply text-xs text-gray-500 dark:text-gray-400;
}

.footer-stats {
  @apply flex flex-wrap items-center gap-x-1.5 gap-y-1;
}

.footer-actions {
  @apply flex items-center gap-1 flex-shrink-0;
}

.icon-action {
  @apply inline-flex items-center justify-center w-7 h-7 rounded-md;
  @apply text-gray-500 dark:text-gray-400;
  @apply hover:bg-gray-100 dark:hover:bg-gray-800 hover:text-gray-800 dark:hover:text-gray-100;
  @apply coarse:w-11 coarse:h-11;
}

/* Hover-revealed on pointer devices, always visible on touch and on keyboard focus. */
.hover-action {
  @apply opacity-0 group-hover:opacity-100 focus-visible:opacity-100 coarse:opacity-100;
  transition: opacity 120ms ease;
}

.retry-action {
  @apply inline-flex items-center gap-1 h-7 px-2 rounded-md font-medium;
  @apply text-blue-700 dark:text-blue-300 hover:bg-blue-50 dark:hover:bg-blue-900/30;
  @apply coarse:h-11;
}

.badge {
  @apply px-1.5 py-0.5 rounded text-[10px] uppercase tracking-wide font-semibold;
}

.badge-compacted { @apply bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300; }
.badge-cancelled { @apply bg-gray-200 text-gray-700 dark:bg-gray-700 dark:text-gray-200; }
.badge-warning { @apply bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300; }

.trace-link {
  @apply inline-flex items-center gap-0.5 font-medium;
  @apply text-blue-700 dark:text-blue-400 hover:underline;
}

.warning-text {
  @apply mt-2 text-sm text-red-600 dark:text-red-400;
}

/* ---- markdown body ---- */
.message-content {
  @apply text-gray-800 dark:text-gray-200 leading-relaxed break-words;
}

.message-content :deep(h1) { @apply text-xl font-bold mt-4 mb-2; }
.message-content :deep(h2) { @apply text-lg font-semibold mt-4 mb-2; }
.message-content :deep(h3) { @apply text-base font-semibold mt-3 mb-1; }
.message-content :deep(p) { @apply mb-2; }
.message-content > :deep(*:last-child) { @apply mb-0; }

/* list-outside keeps wrapped lines and nested lists aligned with the first line. */
.message-content :deep(ul) { @apply list-disc list-outside mb-2 pl-6; }
.message-content :deep(ol) { @apply list-decimal list-outside mb-2 pl-6; }
.message-content :deep(li) { @apply mb-0.5; }
.message-content :deep(li > ul),
.message-content :deep(li > ol) { @apply mt-0.5 mb-0; }

.message-content :deep(hr) {
  @apply my-4 border-0 border-t border-gray-200 dark:border-gray-700;
}

.message-content :deep(del) {
  @apply line-through text-gray-500 dark:text-gray-400;
}

.message-content :deep(blockquote) {
  @apply border-l-4 border-gray-300 dark:border-gray-600 pl-4 italic my-2;
}

.message-content :deep(a) {
  @apply text-blue-700 dark:text-blue-400 underline hover:text-blue-900 dark:hover:text-blue-300;
}

/* Tables scroll sideways inside their wrapper instead of forcing a minimum width. */
.message-content :deep(.table-wrapper) {
  @apply overflow-x-auto my-3 rounded-lg;
  @apply border border-gray-200 dark:border-gray-700;
}

.message-content :deep(table.markdown-table) {
  @apply w-full border-collapse text-sm;
  @apply bg-white dark:bg-gray-800;
}

.message-content :deep(table.markdown-table thead) {
  @apply bg-gray-100 dark:bg-gray-700/60;
}

.message-content :deep(table.markdown-table th) {
  @apply font-semibold text-left px-3 py-2 whitespace-nowrap;
  @apply border-b border-gray-200 dark:border-gray-600;
  @apply text-gray-900 dark:text-gray-100;
}

.message-content :deep(table.markdown-table tbody tr) {
  @apply border-b border-gray-200 dark:border-gray-700;
}

.message-content :deep(table.markdown-table tbody tr:last-child) {
  @apply border-b-0;
}

.message-content :deep(table.markdown-table tbody tr:hover) {
  @apply bg-blue-50/60 dark:bg-blue-900/20;
}

.message-content :deep(table.markdown-table td) {
  @apply px-3 py-2 text-gray-700 dark:text-gray-300;
}

/* Code blocks follow the page theme (token colours are in assets/css/main.css). */
.message-content :deep(pre) {
  @apply p-3 rounded-lg overflow-x-auto my-3 text-sm;
  @apply bg-gray-100 dark:bg-gray-950 border border-gray-200 dark:border-gray-700;
}

.message-content :deep(pre code) {
  @apply bg-transparent p-0 font-mono text-sm;
}

.message-content :deep(code:not(pre code)) {
  @apply px-1.5 py-0.5 rounded text-[0.875em] font-mono;
  @apply bg-gray-100 dark:bg-gray-800 text-pink-700 dark:text-pink-300;
}

/* Long tables / code blocks: clamped until "Show all" is pressed. */
.message-content :deep(.clamped) {
  max-height: 22rem;
  overflow-y: hidden;
  -webkit-mask-image: linear-gradient(to bottom, #000 70%, transparent);
  mask-image: linear-gradient(to bottom, #000 70%, transparent);
}

.message-content :deep(.clamp-toggle) {
  @apply -mt-1 mb-3 px-2 py-1 rounded-md text-xs font-medium;
  @apply text-blue-700 dark:text-blue-300 hover:bg-blue-50 dark:hover:bg-blue-900/30;
}
</style>
