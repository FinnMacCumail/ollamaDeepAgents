<script setup lang="ts">
/**
 * What the agent did during one turn, folded into a single line above the answer:
 * "3 NetBox calls · 1 error · 1m 14s". Opens to the tool steps (each its own panel with
 * arguments and result) and a usage panel with the per-model-call table.
 *
 * It is open while the turn is working and no answer text has arrived, then closes when the
 * answer starts, unless the user toggled it by hand during the turn.
 */
import type { ToolCall, ToolCallStatus, TurnMeta } from '~/types/chat'
import { formatMs, formatSeconds, formatTokens, formatTps } from '~/utils/formatters'
import { summariseToolCall, summariseTurn } from '~/utils/toolSummary'

const props = withDefaults(defineProps<{
  toolCalls: ToolCall[]
  meta?: TurnMeta | null
  isStreaming?: boolean
  /** True once answer text exists for this turn. */
  hasText?: boolean
}>(), { meta: null, isStreaming: false, hasText: false })

const open = ref(props.isStreaming && !props.hasText)
/** Set once the user opens or closes the panel by hand; auto-collapse then stays out of it. */
const userToggled = ref(false)

watch(() => props.hasText, (hasText) => {
  if (hasText && props.isStreaming && !userToggled.value) open.value = false
})

const usage = computed(() => props.meta?.usage ?? null)
const calls = computed(() => usage.value?.calls ?? [])
const lastCall = computed(() => (calls.value.length ? calls.value[calls.value.length - 1] : null))

const errorCount = computed(() =>
  props.toolCalls.filter(t => t.status === 'validation_error' || t.status === 'api_error').length
)
const pendingCount = computed(() => props.toolCalls.filter(t => displayStatus(t) === 'pending').length)

/**
 * A call still "pending" on a finished turn never got its result (the turn was cancelled or
 * failed first). Show it as interrupted instead of leaving a "running" pill pulsing forever.
 */
type DisplayStatus = ToolCallStatus | 'interrupted'
const displayStatus = (tc: ToolCall): DisplayStatus =>
  tc.status === 'pending' && !props.isStreaming ? 'interrupted' : tc.status

const summary = computed(() =>
  summariseTurn(
    props.toolCalls.map(tc => ({ status: displayStatus(tc) })),
    props.meta ? formatSeconds(props.meta.elapsedS) : ''
  )
)

const usageSummary = computed(() => {
  const u = usage.value
  if (!u) return ''
  const parts = [
    `${u.modelCalls} model call${u.modelCalls === 1 ? '' : 's'}`,
    `in ${formatTokens(u.promptTokensTotal)}${u.cacheReadTotal ? ` (cached ${formatTokens(u.cacheReadTotal)})` : ''}`,
    `out ${formatTokens(u.completionTokensTotal)}`
  ]
  if (lastCall.value?.decodeTps != null) parts.push(`decode ${formatTps(lastCall.value.decodeTps)}`)
  return parts.join(' · ')
})

const statusLabel = (s: DisplayStatus) => {
  switch (s) {
    case 'ok': return 'ok'
    case 'interrupted': return 'no result'
    case 'validation_error': return 'validation error'
    case 'api_error': return 'API error'
    default: return 'running'
  }
}

const prettyArgs = (tc: ToolCall): string => {
  try { return JSON.stringify(tc.args ?? {}, null, 2) } catch { return '' }
}

/** Pretty-print the result when the whole preview is JSON; otherwise show it as sent. */
const prettyResult = (tc: ToolCall): string => {
  const raw = tc.preview ?? ''
  if (tc.truncated) return raw
  try { return JSON.stringify(JSON.parse(raw), null, 2) } catch { return raw }
}
</script>

<template>
  <div class="turn-activity">
    <Disclosure v-model:open="open" summary-class="activity-summary" @toggle="userToggled = true">
      <template #summary>
        <span class="activity-headline" :class="{ 'has-errors': errorCount > 0, 'is-running': pendingCount > 0 }">{{ summary }}</span>
      </template>

      <div class="activity-body">
        <ol v-if="toolCalls.length" class="step-list">
          <li v-for="tc in toolCalls" :key="tc.callId" class="step">
            <Disclosure summary-class="step-summary">
              <template #summary>
                <span class="status-pill" :class="`status-${displayStatus(tc)}`">{{ statusLabel(displayStatus(tc)) }}</span>
                <code class="tool-name">{{ tc.name }}</code>
                <span class="tool-summary">{{ summariseToolCall(tc.name, tc.args) }}</span>
              </template>
              <div class="step-detail">
                <p class="detail-label">Arguments</p>
                <pre class="detail-pre thin-scroll">{{ prettyArgs(tc) }}</pre>
                <template v-if="tc.preview">
                  <p class="detail-label">Result</p>
                  <pre class="detail-pre thin-scroll">{{ prettyResult(tc) }}<span v-if="tc.truncated" class="truncated-note">
... (truncated; the model received the full result)</span></pre>
                </template>
                <p v-else-if="displayStatus(tc) === 'pending'" class="detail-waiting">Waiting for the result...</p>
                <p v-else class="detail-waiting">The turn ended before this call returned a result.</p>
              </div>
            </Disclosure>
          </li>
        </ol>

        <Disclosure v-if="usage && calls.length" summary-class="step-summary" class="usage-panel">
          <template #summary>
            <span class="usage-title">Usage</span>
            <span class="tool-summary">{{ usageSummary }}</span>
          </template>
          <div class="usage-scroll thin-scroll">
            <table class="call-table">
              <thead>
                <tr>
                  <th>call</th><th>ctx in</th><th>cached</th><th>out</th>
                  <th>prefill</th><th>decode</th><th>prompt</th><th>predict</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="c in calls" :key="c.callIndex">
                  <td>#{{ c.callIndex }}</td>
                  <td>{{ formatTokens(c.inputTokens) }}</td>
                  <td>{{ formatTokens(c.cacheRead) }}</td>
                  <td>{{ formatTokens(c.outputTokens) }}</td>
                  <td>{{ formatTps(c.prefillTps) }}</td>
                  <td>{{ formatTps(c.decodeTps) }}</td>
                  <td>{{ formatMs(c.promptMs) }}</td>
                  <td>{{ formatMs(c.predictedMs) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </Disclosure>
      </div>
    </Disclosure>
  </div>
</template>

<style scoped>
.turn-activity {
  @apply mb-2 text-sm;
}

.turn-activity :deep(.activity-summary) {
  @apply w-auto max-w-full px-2 py-1 -ml-2 rounded-lg flex-wrap;
  @apply text-gray-600 dark:text-gray-300;
  @apply hover:bg-gray-100 dark:hover:bg-gray-800;
}

.activity-headline {
  @apply font-medium;
}

.activity-headline.has-errors {
  @apply text-orange-700 dark:text-orange-300;
}

.activity-headline.is-running {
  animation: softPulse 1.4s ease-in-out infinite;
}

.activity-body {
  @apply mt-1 mb-2 rounded-lg border border-gray-200 dark:border-gray-700;
  @apply bg-white dark:bg-gray-800/50 divide-y divide-gray-200 dark:divide-gray-700;
}

.step-list {
  @apply divide-y divide-gray-200 dark:divide-gray-700;
}

.turn-activity :deep(.step-summary) {
  @apply px-3 py-2 gap-2 text-xs;
  @apply hover:bg-gray-50 dark:hover:bg-gray-800;
}

.status-pill {
  @apply px-1.5 py-0.5 rounded text-[10px] uppercase tracking-wide font-semibold whitespace-nowrap;
}

.status-ok { @apply bg-green-100 text-green-800 dark:bg-green-900/40 dark:text-green-300; }
.status-pending { @apply bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200; animation: softPulse 1.4s ease-in-out infinite; }
.status-interrupted { @apply bg-gray-200 text-gray-700 dark:bg-gray-700 dark:text-gray-200; }
.status-validation_error { @apply bg-orange-100 text-orange-800 dark:bg-orange-900/40 dark:text-orange-200; }
.status-api_error { @apply bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300; }

.tool-name {
  @apply font-mono text-gray-800 dark:text-gray-100 whitespace-nowrap;
}

.tool-summary {
  @apply flex-1 min-w-0 truncate font-mono text-gray-500 dark:text-gray-400;
}

.usage-title {
  @apply font-semibold text-gray-700 dark:text-gray-200;
}

.step-detail {
  @apply px-3 pb-3 space-y-1;
}

.detail-label {
  @apply text-xs font-semibold text-gray-500 dark:text-gray-400 pt-1;
}

.detail-pre {
  @apply p-2 rounded font-mono text-xs;
  @apply bg-gray-100 text-gray-800 dark:bg-gray-900 dark:text-gray-100;
  @apply whitespace-pre-wrap break-words max-h-64 overflow-auto;
}

.detail-waiting {
  @apply text-xs italic text-gray-500 dark:text-gray-400;
}

.truncated-note {
  @apply text-gray-500 dark:text-gray-400 italic;
}

.usage-scroll {
  @apply px-3 pb-3 overflow-x-auto;
}

.call-table {
  @apply w-full text-xs font-mono border-collapse;
}

.call-table th {
  @apply text-left font-semibold text-gray-600 dark:text-gray-300 pr-3 pb-1 border-b border-gray-200 dark:border-gray-700;
}

.call-table td {
  @apply pr-3 py-0.5 text-gray-700 dark:text-gray-300 whitespace-nowrap;
}

@keyframes softPulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.45; }
}
</style>
