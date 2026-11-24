<script setup lang="ts">
/** Renders the toast queue from useToasts(). Polite live region; one optional action each. */
const { toasts, dismiss } = useToasts()

const runAction = (id: number, action?: () => void) => {
  action?.()
  dismiss(id)
}
</script>

<template>
  <div class="toast-host" role="status" aria-live="polite">
    <TransitionGroup name="toast">
      <div v-for="toast in toasts" :key="toast.id" class="toast">
        <span class="toast-text">{{ toast.text }}</span>
        <button
          v-if="toast.actionLabel"
          type="button"
          class="toast-action"
          @click="runAction(toast.id, toast.onAction)"
        >
          {{ toast.actionLabel }}
        </button>
        <button type="button" class="toast-close" aria-label="Dismiss notification" @click="dismiss(toast.id)">
          <AppIcon name="x" class="w-4 h-4" />
        </button>
      </div>
    </TransitionGroup>
  </div>
</template>

<style scoped>
.toast-host {
  @apply fixed inset-x-0 bottom-28 z-[60] flex flex-col items-center gap-2 px-4 pointer-events-none;
}

.toast {
  @apply pointer-events-auto flex items-center gap-3 max-w-md w-full sm:w-auto;
  @apply pl-4 pr-2 py-2 rounded-lg shadow-lg text-sm;
  @apply bg-gray-900 text-white dark:bg-gray-100 dark:text-gray-900;
}

.toast-text {
  @apply flex-1;
}

.toast-action {
  @apply px-2 py-1 rounded font-semibold text-blue-300 dark:text-blue-700 hover:underline whitespace-nowrap;
}

.toast-close {
  @apply inline-flex items-center justify-center w-7 h-7 rounded opacity-70 hover:opacity-100;
}

.toast-enter-active, .toast-leave-active {
  transition: opacity 150ms ease, transform 150ms ease;
}

.toast-enter-from, .toast-leave-to {
  opacity: 0;
  transform: translateY(6px);
}
</style>
