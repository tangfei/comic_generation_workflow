import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createBackdropDismiss } from '../src/modal_backdrop.ts'

const point = (x: number, y: number, id = 1) => ({ clientX: x, clientY: y, pointerId: id, button: 0, isPrimary: true })
const create = () => createBackdropDismiss(() => ({ left: 100, right: 500, top: 100, bottom: 500 }))
test('clicking the backdrop closes once', () => {
  const guard = create()
  guard.pointerDown(point(20, 20)); guard.pointerUp(point(20, 20))
  assert.equal(guard.click(point(20, 20)), true)
  assert.equal(guard.click(point(20, 20)), false)
})
test('text selection ending on the backdrop does not close', () => {
  const guard = create()
  guard.pointerDown(point(200, 200)); guard.pointerUp(point(20, 20))
  assert.equal(guard.click(point(20, 20)), false)
})
test('content and dialog padding clicks do not close', () => {
  const guard = create()
  guard.pointerDown(point(105, 105)); guard.pointerUp(point(105, 105))
  assert.equal(guard.click(point(105, 105)), false)
})
test('backdrop drag, outside-to-inside and cancelled touch do not close', () => {
  const guard = create()
  guard.pointerDown(point(10, 10)); guard.pointerUp(point(90, 10))
  assert.equal(guard.click(point(90, 10)), false)
  guard.pointerDown(point(10, 10)); guard.pointerUp(point(200, 200))
  assert.equal(guard.click(point(200, 200)), false)
  guard.pointerDown(point(10, 10)); guard.reset(); guard.pointerUp(point(10, 10))
  assert.equal(guard.click(point(10, 10)), false)
})
test('right click, mismatched pointers and synthetic clicks do not close', () => {
  const guard = create()
  assert.equal(guard.click(point(20, 20)), false)
  guard.pointerDown({ ...point(20, 20), button: 2 }); guard.pointerUp(point(20, 20))
  assert.equal(guard.click(point(20, 20)), false)
  guard.pointerDown(point(20, 20, 1)); guard.pointerUp(point(20, 20, 2))
  assert.equal(guard.click(point(20, 20)), false)
})
