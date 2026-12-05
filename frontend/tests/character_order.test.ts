import assert from 'node:assert/strict'
import { test } from 'node:test'
import { orderCharacters } from '../src/character_order.ts'
import { replacePoseHint } from '../src/pose_hint.ts'

test('characters use source appearance order ahead of creation date', () => {
  const rows = [{name:'later',first_appearance:'200',created_at:'2020'}, {name:'first',first_appearance:'0',created_at:'2026'}]
  assert.deepEqual(orderCharacters(rows).map(r=>r.name), ['first','later'])
  assert.equal(rows[0].name,'later')
})
test('unknown source offsets use ascending creation date with stable ties', () => {
  const rows = [{name:'new',created_at:'2026'}, {name:'old',created_at:'2020'}, {name:'tie',created_at:'2026'}]
  assert.deepEqual(orderCharacters(rows).map(r=>r.name), ['old','new','tie'])
})
test('selecting a new studio pose replaces previous pose hint', () => {
  assert.equal(replacePoseHint('保留蓝色衣服\n姿势参考：站立','坐在椅子上'), '保留蓝色衣服\n姿势参考：坐在椅子上')
})
