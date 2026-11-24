/**
 * Persisted UI preferences (not conversation data): sidebar collapse, closed sidebar groups,
 * usage panel. One shared ref for the whole app.
 *
 * SSR: `initOnMounted` keeps the first client render identical to the server HTML. Layout that
 * must be right on first paint (the collapsed sidebar) is driven by <html data-sidebar>, which
 * the inline head script in nuxt.config.ts sets before the app boots.
 */
import { useStorage, type RemovableRef } from '@vueuse/core'

export const UI_STATE_KEY = 'netbox-web-chat-ui'

interface UiState {
  sidebarCollapsed: boolean
  closedGroups: string[]
  usageOpen: boolean
}

let state: RemovableRef<UiState> | null = null

export const useUiState = () => {
  if (!state) {
    state = useStorage<UiState>(
      UI_STATE_KEY,
      { sidebarCollapsed: false, closedGroups: [], usageOpen: false },
      undefined,
      { initOnMounted: true, mergeDefaults: true }
    )
    if (import.meta.client) {
      watch(
        () => state!.value.sidebarCollapsed,
        (collapsed) => {
          document.documentElement.dataset.sidebar = collapsed ? 'collapsed' : 'open'
        }
      )
    }
  }
  const s = state

  const sidebarCollapsed = computed({
    get: () => s.value.sidebarCollapsed,
    set: (v: boolean) => { s.value.sidebarCollapsed = v }
  })

  const usageOpen = computed({
    get: () => s.value.usageOpen,
    set: (v: boolean) => { s.value.usageOpen = v }
  })

  const isGroupClosed = (key: string) => s.value.closedGroups.includes(key)

  const setGroupClosed = (key: string, closed: boolean) => {
    const rest = s.value.closedGroups.filter(k => k !== key)
    s.value.closedGroups = closed ? [...rest, key] : rest
  }

  return { sidebarCollapsed, usageOpen, isGroupClosed, setGroupClosed }
}
