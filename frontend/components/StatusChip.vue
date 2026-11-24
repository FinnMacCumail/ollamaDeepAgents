<script setup lang="ts">
/**
 * Header status: one chip (connection + model slot + context pressure) that opens a panel
 * with the detail. Replaces the separate connection indicator and context gauge, whose detail
 * lived in hover tooltips that touch users could not open.
 */
import { onClickOutside, useMediaQuery, useMounted } from '@vueuse/core'
import { useFocusTrap } from '@vueuse/integrations/useFocusTrap'
import type { ConnectionState } from '~/types/chat'
import { formatTokens } from '~/utils/formatters'
import { serverLabel, serverProtocol } from '~/utils/serverLabel'

const props = withDefaults(defineProps<{
  connectionState: ConnectionState
  /** Prompt tokens of the last model call (resident context). */
  contextTokens: number | null
  /** Model name from the socket's `connected` chunk, used until /status answers. */
  fallbackModel?: string
}>(), { fallbackModel: '' })

const emit = defineEmits<{ reconnect: [] }>()

const { status, statusError } = useServerStatus()

const open = ref(false)
const root = ref<HTMLElement>()
const chipEl = ref<HTMLButtonElement>()
const panelEl = ref<HTMLElement>()
const panelId = useId()
const titleId = useId()
const helpOpen = ref(false)

/** Below Tailwind's `sm` the panel is a bottom sheet (a modal dialog); above it, a popover. */
// False until mounted: the server renders the popover form, and hydration does not patch a
// differing attribute, so the switch has to happen as a normal update afterwards.
const mounted = useMounted()
const narrow = useMediaQuery('(max-width: 639.98px)')
const isSheet = computed(() => mounted.value && narrow.value)
const sheetActive = computed(() => isSheet.value && open.value)

const { activate, deactivate } = useFocusTrap(panelEl, {
  immediate: false,
  escapeDeactivates: false,
  allowOutsideClick: true,
  fallbackFocus: () => panelEl.value as HTMLElement
})

watch(sheetActive, (active) => {
  if (active) nextTick(() => activate())
  else deactivate()
})

/** Close and hand focus back to the chip (keyboard and close-button paths). */
const close = () => {
  open.value = false
  nextTick(() => chipEl.value?.focus())
}

// A tap on the sheet's backdrop lands inside `root`, so it has its own handler.
onClickOutside(root, () => { open.value = false })

const onKeydown = (event: KeyboardEvent) => {
  if (event.key === 'Escape' && open.value) {
    event.preventDefault()
    event.stopPropagation()
    close()
  }
}

const busy = computed(() => Boolean(status.value?.turnRunning || status.value?.slotBusy))
const modelName = computed(() => status.value?.model || props.fallbackModel || '')
const nCtx = computed(() => status.value?.nCtx ?? null)

const state = computed<'offline' | 'connecting' | 'busy' | 'idle'>(() => {
  if (props.connectionState.connecting) return 'connecting'
  if (!props.connectionState.connected) return 'offline'
  return busy.value ? 'busy' : 'idle'
})

const stateLabel = computed(() => ({
  offline: props.connectionState.error ? 'Connection error' : 'Offline',
  connecting: 'Connecting',
  busy: 'Busy',
  idle: 'Idle'
}[state.value]))

const contextPct = computed(() => {
  if (props.contextTokens == null || !nCtx.value) return null
  return Math.round((props.contextTokens / nCtx.value) * 1000) / 10
})

const triggerPct = computed(() => {
  const trigger = status.value?.compactionTriggerTokens
  if (!nCtx.value || !trigger) return null
  return Math.min(100, Math.round((trigger / nCtx.value) * 1000) / 10)
})

/** Amber above 50% of the window, red above 85% (the compaction trigger). */
const contextLevel = computed<'none' | 'neutral' | 'amber' | 'red'>(() => {
  if (contextPct.value === null) return 'none'
  if (contextPct.value >= 85) return 'red'
  if (contextPct.value >= 50) return 'amber'
  return 'neutral'
})

const server = computed(() => (status.value ? serverLabel(status.value.server, status.value.backend) : ''))
const protocol = computed(() => (status.value ? serverProtocol(status.value.server, status.value.backend) : null))

/** One line of live state: connection, then the model slot and queue once /status has answered. */
const liveFacts = computed(() => {
  const facts = [props.connectionState.connected ? 'Connected' : stateLabel.value]
  if (!status.value) {
    facts.push(statusError.value ? 'server status unavailable' : 'checking server...')
    return facts
  }
  facts.push(busy.value ? 'model busy' : 'model free')
  if (status.value.queueDepth > 0) facts.push(`${status.value.queueDepth} queued`)
  return facts
})

const showReconnect = computed(() =>
  !props.connectionState.connected &&
  !props.connectionState.connecting &&
  props.connectionState.reconnectAttempts >= 5
)

const summary = computed(() => {
  const parts = [`Status: ${stateLabel.value}`]
  if (modelName.value) parts.push(`model ${modelName.value}`)
  if (contextPct.value !== null) parts.push(`context ${contextPct.value}%`)
  return `${parts.join(', ')}. Click for details.`
})
</script>

<template>
  <div ref="root" class="status-chip-root" @keydown="onKeydown">
    <button
      ref="chipEl"
      type="button"
      class="status-chip"
      :aria-expanded="open"
      :aria-controls="panelId"
      :aria-label="summary"
      :title="summary"
      @click="open = !open"
    >
      <span class="status-dot" :class="`dot-${state}`" />
      <span v-if="modelName" class="chip-model">{{ modelName }}</span>
      <span class="chip-state">{{ stateLabel.toLowerCase() }}</span>
      <span v-if="status && status.queueDepth > 0" class="chip-queue">queued {{ status.queueDepth }}</span>
      <span
        v-if="contextLevel === 'amber' || contextLevel === 'red'"
        class="chip-context"
        :class="`level-${contextLevel}`"
      >ctx {{ contextPct }}%</span>
    </button>

    <div v-show="open" class="status-backdrop" aria-hidden="true" @click="open = false" />

    <div
      v-show="open"
      :id="panelId"
      ref="panelEl"
      class="status-panel"
      :role="isSheet ? 'dialog' : 'group'"
      :aria-modal="isSheet ? 'true' : undefined"
      :aria-labelledby="titleId"
      tabindex="-1"
    >
      <div class="panel-header">
        <h2 :id="titleId" class="panel-title">Server status</h2>
        <button type="button" class="panel-close" aria-label="Close server status" @click="close">
          <AppIcon name="x" />
        </button>
      </div>

      <p class="live-line">
        <span class="status-dot" :class="`dot-${state}`" />
        <span>{{ liveFacts.join(' · ') }}</span>
      </p>

      <section v-if="status" class="panel-section" aria-label="Model">
        <h3 class="section-heading">Model</h3>
        <dl class="kv">
          <div class="kv-row">
            <dt>Server</dt>
            <dd>{{ server }}<span v-if="protocol" class="kv-aside"> ({{ protocol }} API)</span></dd>
          </div>
          <div class="kv-row">
            <dt>Model</dt>
            <dd class="kv-code">{{ status.model }}</dd>
          </div>
        </dl>
      </section>

      <section class="panel-section" aria-label="Context">
        <h3 class="section-heading">Context</h3>
        <div
          class="context-track"
          :class="`level-${contextLevel}`"
          role="meter"
          aria-label="Context used"
          aria-valuemin="0"
          aria-valuemax="100"
          :aria-valuenow="contextPct ?? 0"
          :aria-valuetext="contextPct === null ? 'No turns yet' : `${contextPct}% of the window`"
        >
          <div class="context-fill" :style="{ width: `${Math.min(100, contextPct ?? 0)}%` }" />
          <div v-if="triggerPct !== null" class="context-marker" :style="{ left: `${triggerPct}%` }" />
        </div>
        <p class="context-caption">
          <span>
            <template v-if="contextTokens != null && nCtx">
              {{ formatTokens(contextTokens) }} of {{ formatTokens(nCtx) }} tokens ({{ contextPct }}%)
            </template>
            <template v-else-if="contextTokens != null">{{ formatTokens(contextTokens) }} tokens</template>
            <template v-else-if="nCtx">No turns yet · {{ formatTokens(nCtx) }}-token window</template>
            <template v-else>No turns yet</template>
          </span>
          <span v-if="status?.compactionTriggerTokens">
            Summarised at {{ formatTokens(status.compactionTriggerTokens) }}
          </span>
          <span v-if="status?.promptCacheTokens != null">
            {{ formatTokens(status.promptCacheTokens) }} cached
          </span>
        </p>
        <Disclosure v-model:open="helpOpen" :chevron="false" summary-class="help-summary">
          <template #summary>
            <AppIcon name="info" class="w-3.5 h-3.5" />
            <span>What is this?</span>
          </template>
          <p class="context-note">
            The bar shows the prompt size of the last model call. Answers slow down as it fills,
            and the conversation is summarised when it reaches the marker. "New conversation"
            resets it.
          </p>
        </Disclosure>
      </section>

      <p v-if="connectionState.error && !connectionState.connecting" class="status-error-text">
        {{ connectionState.error }}
      </p>
      <button v-if="showReconnect" type="button" class="reconnect-button" @click="emit('reconnect')">
        Reconnect
      </button>
    </div>
  </div>
</template>

<style scoped>
.status-chip-root {
  @apply relative flex-shrink-0;
}

.status-chip {
  @apply inline-flex items-center gap-2 h-9 px-3 rounded-full text-sm;
  @apply bg-gray-100 dark:bg-gray-700/60 text-gray-700 dark:text-gray-200;
  @apply hover:bg-gray-200 dark:hover:bg-gray-700;
  @apply coarse:h-11;
}

.status-dot {
  @apply w-2 h-2 rounded-full flex-shrink-0;
}

.dot-idle { @apply bg-green-500; }
.dot-busy { @apply bg-amber-500; animation: softPulse 1.4s ease-in-out infinite; }
.dot-connecting { @apply bg-amber-500; animation: softPulse 1.4s ease-in-out infinite; }
.dot-offline { @apply bg-red-500; }

.chip-model {
  @apply hidden md:inline font-mono text-xs truncate max-w-[18ch];
}

.chip-state {
  @apply text-xs;
}

.chip-queue {
  @apply hidden sm:inline text-xs text-gray-500 dark:text-gray-400;
}

.chip-context {
  @apply text-xs font-semibold px-1.5 py-0.5 rounded;
}

.chip-context.level-amber { @apply bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200; }
.chip-context.level-red { @apply bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300; }

/* Wide: a popover under the chip. Its content box is the container the key/value grid
   measures, so the grid responds to the panel's width, not the viewport's. */
.status-panel {
  @apply absolute right-0 top-full mt-2 z-50 w-80 p-4 space-y-4;
  @apply rounded-xl shadow-lg text-sm;
  @apply bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700;
  @apply text-gray-800 dark:text-gray-100;
  max-height: calc(100dvh - var(--app-header-h) - 1rem);
  overflow-y: auto;
  container-type: inline-size;
}

.status-backdrop {
  @apply hidden;
}

.panel-header {
  @apply hidden;
}

/* Narrow: a bottom sheet across the full width, so nothing depends on where the chip sits. */
@media (max-width: 639.98px) {
  .status-panel {
    @apply fixed inset-x-0 bottom-0 top-auto mt-0 w-auto rounded-b-none rounded-t-2xl border-x-0 border-b-0;
    max-height: 85dvh;
    padding-bottom: max(1rem, env(safe-area-inset-bottom));
    padding-left: max(1rem, env(safe-area-inset-left));
    padding-right: max(1rem, env(safe-area-inset-right));
  }

  .status-backdrop {
    @apply block fixed inset-0 z-40 bg-black/40;
  }

  .panel-header {
    @apply flex items-center justify-between gap-3;
  }
}

.panel-title {
  @apply text-base font-semibold;
}

.panel-close {
  @apply inline-flex items-center justify-center w-11 h-11 -my-2 -mr-2 rounded-lg;
  @apply text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700;
}

.live-line {
  @apply flex items-center gap-2 font-medium;
}

.panel-section {
  @apply space-y-2;
}

.section-heading {
  @apply text-xs font-semibold uppercase tracking-wide text-gray-500 dark:text-gray-400;
}

/* Label and value side by side, values sharing one left edge. */
.kv {
  @apply grid gap-x-4 gap-y-1.5;
  grid-template-columns: max-content minmax(0, 1fr);
}

.kv-row {
  @apply grid items-baseline;
  grid-column: 1 / -1;
  grid-template-columns: subgrid;
}

.kv dt {
  @apply text-gray-500 dark:text-gray-400;
}

.kv dd {
  @apply min-w-0;
  overflow-wrap: anywhere;
}

.kv-code {
  @apply font-mono;
  font-size: 0.8125rem;
}

.kv-aside {
  @apply text-gray-500 dark:text-gray-400;
}

/* Too narrow for two columns: label above value. */
@container (max-width: 16rem) {
  .kv {
    grid-template-columns: minmax(0, 1fr);
    @apply gap-y-2;
  }

  .kv-row {
    @apply gap-y-0;
  }
}

.context-track {
  @apply relative h-2 rounded-full bg-gray-200 dark:bg-gray-700;
}

.context-fill {
  @apply h-full rounded-full bg-blue-500;
  transition: width 300ms ease;
}

.level-amber .context-fill { @apply bg-amber-500; }
.level-red .context-fill { @apply bg-red-500; }

.context-marker {
  @apply absolute -top-1 -bottom-1 w-0.5 bg-gray-700 dark:bg-gray-200;
}

.context-caption {
  @apply flex flex-wrap justify-between gap-x-4 gap-y-0.5 text-xs text-gray-600 dark:text-gray-300;
  font-variant-numeric: tabular-nums;
}

:deep(.help-summary) {
  @apply w-auto py-1 text-xs text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200;
  @apply coarse:min-h-11;
}

.context-note {
  @apply pt-1 text-xs text-gray-500 dark:text-gray-400;
}

.status-error-text {
  @apply text-xs text-red-600 dark:text-red-400;
}

.reconnect-button {
  @apply w-full px-3 py-1.5 rounded-lg text-sm font-medium;
  @apply bg-blue-600 hover:bg-blue-700 text-white;
}

@keyframes softPulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.45; }
}
</style>
