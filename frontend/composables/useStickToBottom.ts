/**
 * Keep a scrolling pane pinned to its bottom while content streams in, but only until the
 * user scrolls away.
 *
 * "The user scrolled up" is detected from input devices (wheel, touch, keys), never from the
 * scroll event alone: streamed content growing the pane also fires scroll events and would
 * otherwise be mistaken for the user leaving the bottom.
 */
import { useEventListener, useResizeObserver } from '@vueuse/core'
import type { Ref } from 'vue'

/** Pixels from the bottom that still count as "at the bottom". */
const THRESHOLD = 70

export function useStickToBottom(
  container: Ref<HTMLElement | undefined>,
  content: Ref<HTMLElement | undefined>
) {
  const pinned = ref(true)

  const distance = (): number => {
    const el = container.value
    return el ? el.scrollHeight - el.scrollTop - el.clientHeight : 0
  }

  const toBottom = (smooth = false) => {
    const el = container.value
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  }

  const releaseIfAway = () => {
    if (distance() > THRESHOLD) pinned.value = false
  }

  useEventListener(container, 'wheel', (e: WheelEvent) => {
    if (e.deltaY < 0) pinned.value = false
  }, { passive: true })
  useEventListener(container, 'touchmove', () => requestAnimationFrame(releaseIfAway), { passive: true })
  useEventListener(container, 'keydown', (e: KeyboardEvent) => {
    if (['PageUp', 'ArrowUp', 'Home'].includes(e.key)) pinned.value = false
  })
  // Dragging the scrollbar thumb: a pointer press on the pane followed by scrolling away.
  useEventListener(container, 'pointerup', () => requestAnimationFrame(releaseIfAway), { passive: true })

  // Coming back to the bottom by any means re-pins.
  useEventListener(container, 'scroll', () => {
    if (distance() <= THRESHOLD) pinned.value = true
  }, { passive: true })

  // Follow growth (streamed text, expanding panels, images) only while pinned.
  useResizeObserver(content, () => {
    if (pinned.value) toBottom()
  })

  /** Re-pin and jump without animation (new message sent, conversation switched). */
  const pin = () => {
    pinned.value = true
    nextTick(() => toBottom())
  }

  /** Re-pin with a smooth scroll (the "Jump to latest" button). */
  const jumpToLatest = () => {
    pinned.value = true
    toBottom(true)
  }

  return { pinned, pin, jumpToLatest }
}
