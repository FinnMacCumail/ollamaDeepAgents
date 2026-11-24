<script setup lang="ts">
/**
 * The one expand/collapse primitive (accordion panel) used across the app.
 *
 * - The summary is a real <button> with aria-expanded / aria-controls.
 * - Height animates with grid-template-rows 0fr -> 1fr (no measuring).
 * - A closed panel is `inert`, so its content is out of the tab order and hidden from
 *   assistive technology.
 * - `lazy` (default) does not render the body until the panel is first opened.
 */
const open = defineModel<boolean>('open', { default: false })

withDefaults(defineProps<{
  lazy?: boolean
  /** Hide the chevron (the summary slot then shows its own affordance). */
  chevron?: boolean
  summaryClass?: string
}>(), { lazy: true, chevron: true, summaryClass: '' })

const emit = defineEmits<{
  /** Fired only for clicks, so callers can tell a user toggle from a programmatic one. */
  toggle: [open: boolean]
}>()

const id = useId()
const everOpened = ref(open.value)
watch(open, (v) => { if (v) everOpened.value = true })

const onClick = () => {
  open.value = !open.value
  emit('toggle', open.value)
}
</script>

<template>
  <div class="disclosure">
    <button
      type="button"
      class="disclosure-summary"
      :class="summaryClass"
      :aria-expanded="open"
      :aria-controls="id"
      @click="onClick"
    >
      <AppIcon v-if="chevron" name="chevron-right" class="disclosure-chevron" :class="{ 'is-open': open }" />
      <slot name="summary" :open="open" />
    </button>
    <div :id="id" class="disclosure-panel" :class="{ 'is-open': open }" :inert="!open">
      <div class="disclosure-inner">
        <slot v-if="!lazy || everOpened" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.disclosure-summary {
  @apply flex items-center gap-1.5 w-full text-left;
}

.disclosure-chevron {
  @apply w-3.5 h-3.5 text-gray-500 dark:text-gray-400;
  transition: transform 150ms ease;
}

.disclosure-chevron.is-open {
  transform: rotate(90deg);
}

.disclosure-panel {
  display: grid;
  grid-template-rows: 0fr;
  transition: grid-template-rows 150ms ease;
}

.disclosure-panel.is-open {
  grid-template-rows: 1fr;
}

.disclosure-inner {
  min-height: 0;
  overflow: hidden;
}
</style>
