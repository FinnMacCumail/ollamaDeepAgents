/**
 * Unsent composer text, kept per conversation so switching conversations or a failed send
 * never loses what was typed.
 */
import { useStorage, type RemovableRef } from '@vueuse/core'

const DRAFTS_KEY = 'netbox-web-chat-drafts'
/** Key used while no conversation is active (e.g. right after "Clear all"). */
const NO_CONVERSATION = '_'

let drafts: RemovableRef<Record<string, string>> | null = null

export const useDrafts = () => {
  if (!drafts) {
    drafts = useStorage<Record<string, string>>(DRAFTS_KEY, {}, undefined, { initOnMounted: true })
  }
  const store = drafts

  const getDraft = (conversationId: string | null): string =>
    store.value[conversationId ?? NO_CONVERSATION] ?? ''

  const setDraft = (conversationId: string | null, text: string) => {
    const key = conversationId ?? NO_CONVERSATION
    const next = { ...store.value }
    if (text) next[key] = text
    else delete next[key]
    store.value = next
  }

  const clearDraft = (conversationId: string | null) => setDraft(conversationId, '')

  return { getDraft, setDraft, clearDraft }
}
