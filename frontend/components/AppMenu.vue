<script setup lang="ts">
/**
 * Menu button (WAI-ARIA menu-button pattern): a "..." trigger and a popup list of actions.
 *
 * The popup is position: fixed, placed from the trigger's rectangle, and teleported out of
 * the scrolling list so it is never clipped. The teleport target is injected (the sidebar
 * provides its <aside>) so the popup stays inside the drawer's focus trap; it falls back to
 * <body>.
 */
import { onClickOutside, useEventListener } from '@vueuse/core'
import type { IconName } from './AppIcon.vue'

export interface MenuItem {
  key: string
  label: string
  icon?: IconName
  danger?: boolean
  disabled?: boolean
  title?: string
}

const props = defineProps<{
  /** Accessible name of the trigger, e.g. "Actions for <conversation>". */
  label: string
  items: MenuItem[]
}>()

const emit = defineEmits<{ select: [key: string] }>()

const MENU_WIDTH = 208
const ITEM_HEIGHT = 36

const target = inject<Ref<HTMLElement | undefined> | null>('menuTarget', null)
const open = ref(false)
const trigger = ref<HTMLButtonElement>()
const menu = ref<HTMLElement>()
const position = ref({ top: 0, left: 0 })
const id = useId()

const place = () => {
  const r = trigger.value?.getBoundingClientRect()
  if (!r) return
  const height = props.items.length * ITEM_HEIGHT + 8
  const fitsBelow = r.bottom + 4 + height <= window.innerHeight
  position.value = {
    top: fitsBelow ? r.bottom + 4 : Math.max(8, r.top - 4 - height),
    left: Math.min(Math.max(8, r.right - MENU_WIDTH), window.innerWidth - MENU_WIDTH - 8)
  }
}

const enabledItems = (): HTMLElement[] =>
  Array.from(menu.value?.querySelectorAll<HTMLElement>('[role="menuitem"]:not([disabled])') ?? [])

const focusItem = (index: number) => {
  const els = enabledItems()
  if (els.length) els[(index + els.length) % els.length].focus()
}

const show = async () => {
  place()
  open.value = true
  await nextTick()
  focusItem(0)
}

const hide = (refocus = true) => {
  if (!open.value) return
  open.value = false
  if (refocus) trigger.value?.focus()
}

const choose = (item: MenuItem) => {
  if (item.disabled) return
  hide()
  emit('select', item.key)
}

const onMenuKeydown = (event: KeyboardEvent) => {
  const els = enabledItems()
  const current = els.indexOf(document.activeElement as HTMLElement)
  switch (event.key) {
    case 'ArrowDown': event.preventDefault(); focusItem(current + 1); break
    case 'ArrowUp': event.preventDefault(); focusItem(current - 1); break
    case 'Home': event.preventDefault(); focusItem(0); break
    case 'End': event.preventDefault(); focusItem(els.length - 1); break
    case 'Escape':
      // Handled here so the page-level Esc (stop the turn / close the drawer) does not fire.
      event.preventDefault()
      event.stopPropagation()
      hide()
      break
    case 'Tab': hide(false); break
  }
}

onClickOutside(menu, () => hide(false), { ignore: [trigger] })
// The popup is fixed; any scroll or resize would leave it detached from its row.
useEventListener('scroll', () => hide(false), { capture: true, passive: true })
useEventListener('resize', () => hide(false), { passive: true })
</script>

<template>
  <span class="app-menu">
  <button
    ref="trigger"
    type="button"
    class="menu-trigger"
    aria-haspopup="menu"
    :aria-expanded="open"
    :aria-controls="open ? id : undefined"
    :aria-label="label"
    :title="label"
    @click.stop="open ? hide() : show()"
    @keydown.down.prevent="show()"
  >
    <AppIcon name="dots" />
  </button>
  <Teleport v-if="open" :to="target ?? 'body'">
    <ul
      :id="id"
      ref="menu"
      role="menu"
      class="menu-popup"
      :aria-label="label"
      :style="{ top: `${position.top}px`, left: `${position.left}px`, width: `${MENU_WIDTH}px` }"
      @keydown="onMenuKeydown"
    >
      <li v-for="item in items" :key="item.key" role="none">
        <button
          type="button"
          role="menuitem"
          class="menu-item"
          :class="{ danger: item.danger }"
          :disabled="item.disabled"
          :title="item.title"
          tabindex="-1"
          @click.stop="choose(item)"
        >
          <AppIcon v-if="item.icon" :name="item.icon" class="menu-item-icon" />
          {{ item.label }}
        </button>
      </li>
    </ul>
  </Teleport>
  </span>
</template>

<style scoped>
.app-menu {
  @apply inline-flex flex-shrink-0;
}

.menu-trigger {
  @apply inline-flex items-center justify-center w-7 h-7 rounded-md flex-shrink-0;
  @apply text-gray-500 dark:text-gray-400;
  @apply hover:bg-gray-200 dark:hover:bg-gray-700 hover:text-gray-800 dark:hover:text-gray-100;
  @apply coarse:w-11 coarse:h-11;
}

.menu-popup {
  @apply fixed z-50 py-1 rounded-lg shadow-lg;
  @apply bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700;
}

.menu-item {
  @apply flex items-center gap-2 w-full px-3 h-9 text-sm text-left;
  @apply text-gray-700 dark:text-gray-200;
  @apply hover:bg-gray-100 dark:hover:bg-gray-700 focus:bg-gray-100 dark:focus:bg-gray-700;
}

.menu-item:focus {
  @apply outline-none;
}

.menu-item.danger {
  @apply text-red-600 dark:text-red-400;
}

.menu-item:disabled {
  @apply opacity-40 cursor-not-allowed hover:bg-transparent;
}

.menu-item-icon {
  @apply w-4 h-4;
}
</style>
