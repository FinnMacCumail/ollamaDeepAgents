<script setup lang="ts">
/**
 * Live one-line progress for the running turn, built from chunks the UI already receives:
 * queue position, the tool currently being called, or "writing the answer". Turns on a local
 * model take minutes, so this stays visible for the whole turn.
 *
 * Deliberately not a live region: it changes every second. Screen readers get the start and
 * the end of a turn from the announcer in pages/index.vue.
 */
import type { ToolCall } from '~/types/chat'
import { formatSeconds } from '~/utils/formatters'
import { summariseToolCall } from '~/utils/toolSummary'

const props = withDefaults(defineProps<{
  phase: 'idle' | 'queued' | 'running'
  queuePosition?: number | null
  elapsedS?: number
  toolCalls?: ToolCall[]
  hasText?: boolean
}>(), { queuePosition: null, elapsedS: 0, toolCalls: () => [], hasText: false })

const activity = computed(() => {
  if (props.phase === 'queued') {
    return props.queuePosition
      ? `Queued behind ${props.queuePosition} other turn${props.queuePosition === 1 ? '' : 's'} (single model slot)`
      : 'Waiting for the model slot'
  }
  const pending = [...props.toolCalls].reverse().find(t => t.status === 'pending')
  if (pending) {
    const detail = summariseToolCall(pending.name, pending.args)
    return `Calling ${pending.name}${detail ? ` (${detail})` : ''}`
  }
  if (props.hasText) return 'Writing the answer'
  return 'Waiting for the model'
})

const elapsed = computed(() => (props.elapsedS ? formatSeconds(props.elapsedS) : ''))
</script>

<template>
  <div class="turn-progress">
    <LoadingSpinner size="sm" aria-label="Turn in progress" />
    <span class="progress-text">{{ activity }}</span>
    <span v-if="elapsed" class="progress-elapsed">· {{ elapsed }}</span>
  </div>
</template>

<style scoped>
.turn-progress {
  @apply flex items-center gap-2 py-2 text-sm text-gray-600 dark:text-gray-300;
}

.progress-text {
  @apply min-w-0 truncate;
}

.progress-elapsed {
  @apply flex-shrink-0 font-mono text-xs text-gray-500 dark:text-gray-400;
}
</style>
