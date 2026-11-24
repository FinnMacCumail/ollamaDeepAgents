<script setup lang="ts">
/** Search box over conversation titles and message text. Esc clears, then blurs. */
import { refDebounced } from '@vueuse/core'

/** Debounced query, so the list is not re-filtered on every keystroke. */
const query = defineModel<string>({ default: '' })

const DEBOUNCE_MS = 120
const raw = ref(query.value)
const debounced = refDebounced(raw, DEBOUNCE_MS)
watch(debounced, (v) => { query.value = v })
watch(query, (v) => { if (v !== debounced.value) raw.value = v })

const input = ref<HTMLInputElement>()

const clear = () => {
  raw.value = ''
  query.value = ''
}

const onKeydown = (event: KeyboardEvent) => {
  if (event.key !== 'Escape') return
  // First Esc clears the query, the next one leaves the field. Either way the page-level
  // Esc handler (stop the turn) must not fire.
  event.preventDefault()
  event.stopPropagation()
  if (raw.value) clear()
  else input.value?.blur()
}

defineExpose({ focus: () => input.value?.focus() })
</script>

<template>
  <div class="sidebar-search">
    <AppIcon name="search" class="search-icon" />
    <input
      ref="input"
      v-model="raw"
      type="search"
      class="search-input"
      placeholder="Search conversations"
      aria-label="Search conversations"
      autocomplete="off"
      spellcheck="false"
      @keydown="onKeydown"
    />
    <button v-if="raw" type="button" class="search-clear" aria-label="Clear search" @click="clear(); input?.focus()">
      <AppIcon name="x" class="w-4 h-4" />
    </button>
  </div>
</template>

<style scoped>
.sidebar-search {
  @apply relative flex items-center mx-3 mt-3;
}

.search-icon {
  @apply absolute left-2.5 w-4 h-4 text-gray-500 dark:text-gray-400 pointer-events-none;
}

.search-input {
  @apply w-full h-9 pl-8 pr-8 rounded-lg text-sm;
  @apply bg-gray-100 dark:bg-gray-800 text-gray-900 dark:text-gray-100;
  @apply placeholder-gray-500 dark:placeholder-gray-400;
  @apply border border-transparent focus:border-blue-500 focus:bg-white dark:focus:bg-gray-900;
  @apply coarse:h-11 coarse:text-base;
}

.search-input:focus {
  @apply outline-none;
}

/* The app draws its own clear button. */
.search-input::-webkit-search-cancel-button {
  display: none;
}

.search-clear {
  @apply absolute right-1 inline-flex items-center justify-center w-7 h-7 rounded;
  @apply text-gray-500 hover:text-gray-800 dark:text-gray-400 dark:hover:text-gray-100;
}
</style>
