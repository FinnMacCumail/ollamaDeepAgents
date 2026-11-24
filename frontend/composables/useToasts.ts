/**
 * Small toast queue (module-level singleton, rendered by ToastHost.vue).
 * A toast may carry one action, e.g. "Undo" after deleting a conversation.
 */

export interface Toast {
  id: number
  text: string
  actionLabel?: string
  onAction?: () => void
}

const MAX_VISIBLE = 3
const toasts = ref<Toast[]>([])
let nextId = 1

const dismiss = (id: number) => {
  toasts.value = toasts.value.filter(t => t.id !== id)
}

const push = (toast: Omit<Toast, 'id'> & { timeoutMs?: number }): number => {
  const id = nextId++
  const { timeoutMs = 5000, ...rest } = toast
  toasts.value = [...toasts.value.slice(-(MAX_VISIBLE - 1)), { id, ...rest }]
  if (import.meta.client) {
    setTimeout(() => dismiss(id), timeoutMs)
  }
  return id
}

export const useToasts = () => ({ toasts, push, dismiss })
