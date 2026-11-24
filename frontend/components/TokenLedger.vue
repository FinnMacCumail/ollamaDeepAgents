<template>
  <!--
    Body of the sidebar's "Usage" panel; the panel itself is a Disclosure in the sidebar.

    The sidebar is a narrow column (18rem), so nothing here is a wide table: totals are stat
    tiles that wrap to fit the column, and each turn is a short stacked row. The layout
    follows the width of this component, not the viewport, and never scrolls sideways.
  -->
  <section class="token-ledger" aria-label="Token usage for this conversation">
    <dl class="tiles">
      <div class="tile">
        <dt>Tokens read</dt>
        <dd>{{ formatTokens(usage.promptTokensTotal) }}</dd>
        <dd v-if="cachedPct !== null" class="tile-sub">{{ cachedPct }}% from cache</dd>
      </div>
      <div class="tile">
        <dt>Tokens written</dt>
        <dd>{{ formatTokens(usage.completionTokensTotal) }}</dd>
      </div>
      <div class="tile">
        <dt>Time</dt>
        <dd>{{ formatSeconds(usage.elapsedSTotal) }}</dd>
        <dd class="tile-sub">{{ plural(usage.turns, 'turn') }} · {{ plural(usage.modelCallsTotal, 'call') }}</dd>
      </div>
      <div class="tile">
        <dt>Context now</dt>
        <dd>{{ usage.contextEnd == null ? 'None yet' : formatTokens(usage.contextEnd) }}</dd>
        <dd v-if="contextPct !== null" class="tile-sub">{{ contextPct }}% of {{ formatTokens(nCtx) }}</dd>
      </div>
    </dl>

    <Disclosure v-if="turns.length" v-model:open="turnsOpen" summary-class="turns-summary">
      <template #summary>
        <span>By turn</span>
        <span class="turns-count">{{ turns.length }}</span>
      </template>
      <ol class="turn-list">
        <li v-for="(t, i) in turns" :key="i" class="turn">
          <p class="turn-head">
            <span class="turn-name">Turn {{ i + 1 }}</span>
            <span v-if="t.compacted" class="badge">compacted</span>
            <span class="turn-time">{{ formatSeconds(t.elapsedS) }}</span>
          </p>
          <p class="turn-detail">
            {{ formatTokens(t.promptTokensTotal) }} read<template v-if="turnCachedPct(t) !== null">, {{ turnCachedPct(t) }}% from cache</template>
          </p>
          <p class="turn-detail">{{ turnFacts(t) }}</p>
        </li>
      </ol>
    </Disclosure>
    <p v-else class="empty">No completed turns yet.</p>
  </section>
</template>

<script setup lang="ts">
import type { ChatMessage, ConversationUsage, TurnUsage } from '~/types/chat'
import { formatSeconds, formatTokens } from '~/utils/formatters'

interface Props {
  usage: ConversationUsage
  messages: ChatMessage[]
  nCtx?: number | null
}

const props = withDefaults(defineProps<Props>(), { nCtx: null })

const turnsOpen = ref(false)

const turns = computed<TurnUsage[]>(() =>
  props.messages
    .filter(m => m.role === 'assistant' && !m.kind && m.meta?.usage)
    .map(m => m.meta!.usage)
)

const pct = (part: number, whole: number | null | undefined): number | null =>
  whole ? Math.round((part / whole) * 100) : null

const cachedPct = computed(() => pct(props.usage.cacheReadTotal, props.usage.promptTokensTotal))

const contextPct = computed(() =>
  props.usage.contextEnd == null ? null : pct(props.usage.contextEnd, props.nCtx))

const turnCachedPct = (t: TurnUsage) => pct(t.cacheReadTotal, t.promptTokensTotal)

/** Second line of a turn: plain text, so it wraps like a sentence in a narrow column. */
const turnFacts = (t: TurnUsage) => [
  `${formatTokens(t.completionTokensTotal)} written`,
  plural(t.modelCalls, 'call'),
  t.contextEnd != null ? `context ${formatTokens(t.contextEnd)}` : ''
].filter(Boolean).join(' · ')

const plural = (n: number, noun: string) => `${n} ${noun}${n === 1 ? '' : 's'}`
</script>

<style scoped>
.token-ledger {
  @apply px-4 pb-3 space-y-2 text-xs;
  font-variant-numeric: tabular-nums;
}

/* As many tiles per row as fit this component's width: two in the sidebar, one if narrower. */
.tiles {
  @apply grid gap-2;
  grid-template-columns: repeat(auto-fit, minmax(6.5rem, 1fr));
}

.tile {
  @apply min-w-0 px-2.5 py-2 rounded-lg;
  @apply bg-white dark:bg-gray-800/60 border border-gray-200 dark:border-gray-700/70;
}

.tile dt {
  @apply text-[11px] leading-4 text-gray-500 dark:text-gray-400;
}

.tile dd {
  @apply text-sm font-semibold text-gray-900 dark:text-gray-100;
  overflow-wrap: anywhere;
}

.tile dd.tile-sub {
  @apply text-[11px] leading-4 font-normal text-gray-500 dark:text-gray-400;
}

:deep(.turns-summary) {
  @apply py-1.5 font-medium text-gray-600 dark:text-gray-300;
  @apply hover:text-gray-900 dark:hover:text-gray-100;
  @apply coarse:min-h-11;
}

.turns-count {
  @apply px-1.5 rounded-full text-[11px] font-normal;
  @apply bg-gray-200 text-gray-600 dark:bg-gray-700 dark:text-gray-300;
}

.turn-list {
  @apply divide-y divide-gray-200 dark:divide-gray-700/70;
}

.turn {
  @apply py-1.5;
}

.turn-head {
  @apply flex items-center gap-2 text-gray-800 dark:text-gray-100;
}

.turn-name {
  @apply font-semibold;
}

.turn-time {
  @apply ml-auto;
}

.turn-detail {
  @apply text-gray-500 dark:text-gray-400;
}

.empty {
  @apply text-gray-500 dark:text-gray-400;
}

.badge {
  @apply px-1.5 py-0.5 rounded text-[10px] uppercase tracking-wide font-semibold;
  @apply bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300;
}
</style>
