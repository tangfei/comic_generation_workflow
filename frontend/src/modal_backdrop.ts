// A drag that starts in the editor must never become a backdrop dismissal.
type Bounds = { left: number; right: number; top: number; bottom: number }
type Point = { clientX: number; clientY: number }
type Pointer = Point & { pointerId: number; button: number; isPrimary: boolean }

export function createBackdropDismiss(getBounds: () => Bounds | undefined) {
  let start: { id: number; x: number; y: number } | undefined
  let eligible = false
  function outside(event: Point) {
    const rect = getBounds()
    return (
      !!rect &&
      (event.clientX < rect.left ||
        event.clientX > rect.right ||
        event.clientY < rect.top ||
        event.clientY > rect.bottom)
    )
  }
  function reset() {
    start = undefined
    eligible = false
  }
  return {
    reset,
    pointerDown(event: Pointer) {
      reset()
      if (event.button === 0 && event.isPrimary && outside(event)) {
        start = { id: event.pointerId, x: event.clientX, y: event.clientY }
      }
    },
    pointerUp(event: Pointer) {
      eligible =
        !!start &&
        start.id === event.pointerId &&
        outside(event) &&
        Math.hypot(event.clientX - start.x, event.clientY - start.y) <= 5
      start = undefined
    },
    click(event: Point) {
      const dismiss = eligible && outside(event)
      reset()
      return dismiss
    },
  }
}
