<script setup lang="ts">
/**
 * Light / dark / system theme switch. The choice is stored under THEME_KEY as
 * 'auto' | 'light' | 'dark'; the inline head script in nuxt.config.ts reads the same key to
 * set class="dark" on <html> before first paint.
 */
import { useColorMode } from '@vueuse/core'

const mode = useColorMode({ storageKey: 'netbox-web-chat-theme' })

// The stored preference is unknown during SSR; show the neutral icon until mounted.
const mounted = ref(false)
onMounted(() => { mounted.value = true })

const ORDER = ['auto', 'light', 'dark'] as const
const LABELS = { auto: 'System', light: 'Light', dark: 'Dark' } as const
const ICONS = { auto: 'monitor', light: 'sun', dark: 'moon' } as const

const preference = computed<'auto' | 'light' | 'dark'>(() =>
  mounted.value ? (mode.store.value as 'auto' | 'light' | 'dark') : 'auto'
)

const cycle = () => {
  const next = ORDER[(ORDER.indexOf(preference.value) + 1) % ORDER.length]
  mode.store.value = next
}

const label = computed(() => `Theme: ${LABELS[preference.value]}. Click to change.`)
</script>

<template>
  <button type="button" class="theme-toggle" :aria-label="label" :title="label" @click="cycle">
    <AppIcon :name="ICONS[preference]" />
  </button>
</template>

<style scoped>
.theme-toggle {
  @apply inline-flex items-center justify-center w-9 h-9 rounded-lg flex-shrink-0;
  @apply text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700;
  @apply coarse:w-11 coarse:h-11;
}
</style>
