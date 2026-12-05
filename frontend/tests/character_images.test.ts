import assert from 'node:assert/strict'
import { test } from 'node:test'
import { characterImages } from '../src/character_images.ts'

test('canonical views replace English aliases and duplicate front', () => {
  const c: any = { main_visual: 'main.png', views: {front: 'old-front.png', side: 'old-side.png', back: 'old-back.png', 侧面: 'side.png', 背面: 'back.png'} }
  assert.deepEqual(characterImages(c), [['主视图', 'main.png'], ['侧面', 'side.png'], ['背面', 'back.png']])
})
test('English-only legacy views remain accessible in Chinese', () => {
  const c: any = { views: {front: 'front.png', side: 'side.png', back: 'back.png'} }
  assert.deepEqual(characterImages(c), [['主视图', 'front.png'], ['侧面', 'side.png'], ['背面', 'back.png']])
})
test('same file is displayed only once', () => {
  const c: any = {main_visual: 'main.png', views: {front: 'main.png', 侧面: 'same.png', side: 'same.png'}}
  assert.equal(characterImages(c).length, 2)
})
