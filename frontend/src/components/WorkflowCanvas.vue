<script setup lang="ts">
import { uiText } from '../i18n'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { api, notice } from '../api'
const props = defineProps<{
  modelValue: string
  nodeInfo: Record<string, any>
  disabled: boolean
  saving?: boolean
  dirty?: boolean
}>()
const emit = defineEmits<{ 'update:modelValue': [value: string]; save: [] }>()
const shell = ref<HTMLElement>(),
  fullscreen = ref(false),
  inspector = ref('parameters'),
  showInspector = ref(true)
async function toggleFullscreen() {
  if (fullscreen.value) {
    if (document.fullscreenElement === shell.value) await document.exitFullscreen()
    fullscreen.value = false
  } else {
    try {
      await shell.value?.requestFullscreen()
    } catch {}
    fullscreen.value = true
  }
  await nextTick()
  fit()
}
function fullscreenChanged() {
  fullscreen.value = document.fullscreenElement === shell.value
  void nextTick(fit)
}
function keys(event: KeyboardEvent) {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
    event.preventDefault()
    if (!props.disabled) emit('save')
    return
  }
  if (event.target instanceof HTMLElement && event.target.closest('input,textarea,select')) return
  if (event.key === 'Escape') {
    connecting.value = undefined
    if (!document.fullscreenElement) fullscreen.value = false
  }
  if (event.key === 'Delete' || event.key === 'Backspace') {
    event.preventDefault()
    removeSelection()
  }
  if (event.key.toLowerCase() === 'f') fit()
}
function kind(n: any) {
  return /Loader|Model|CLIPLoader/.test(n.class_type)
    ? 'model'
    : /Sampler|Scheduler/.test(n.class_type)
      ? 'sampler'
      : /Text|Encode/.test(n.class_type)
        ? 'text'
        : /Save|Preview|Decode/.test(n.class_type)
          ? 'output'
          : 'utility'
}

const graph = ref<any>({ nodes: [], links: [], positions: {} }),
  selected = ref(''),
  selectedLink = ref(-1),
  connecting = ref<any>(),
  zoom = ref(1),
  pan = ref({ x: 30, y: 30 }),
  viewport = ref<HTMLElement>(),
  query = ref(''),
  catalog = ref<any[]>([]),
  metadata = ref<Record<string, any>>({}),
  graphError = ref('')
let dragging: any
watch(
  () => props.nodeInfo,
  (value) => (metadata.value = { ...metadata.value, ...value }),
  { immediate: true }
)
watch(
  () => props.modelValue,
  (value) => {
    try {
      const parsed = JSON.parse(value)
      if (!Array.isArray(parsed.nodes) || !Array.isArray(parsed.links))
        throw new Error('需要nodes和links数组')
      graph.value = parsed
      graphError.value = ''
    } catch (e) {
      graphError.value = String(e)
    }
  },
  { immediate: true }
)
const node = computed(() => graph.value.nodes.find((n: any) => n.id === selected.value))
function pos(n: any) {
  return graph.value.positions?.[n.id] || n.pos || { x: 80, y: 80 }
}
function inputNames(n: any): string[] {
  return [
    ...new Set<string>([
      ...(n.input_names || []),
      ...Object.keys(n.inputs || {}),
      ...graph.value.links.filter((l: any) => l.to === n.id).map((l: any) => l.input),
    ]),
  ]
}
function outputs(n: any) {
  const info = metadata.value[n.class_type] || {}
  const inferred = Math.max(
    -1,
    ...graph.value.links.filter((l: any) => l.from === n.id).map((l: any) => l.from_slot)
  )
  return Array.from({ length: Math.max(info.output?.length || 0, inferred + 1) }, (_, i) => ({
    slot: i,
    name: info.output_name?.[i] || info.output?.[i] || '输出 ' + i,
    type: info.output?.[i],
  }))
}
function rows(n: any) {
  return Math.max(1, inputNames(n).length, outputs(n).length)
}
function publish() {
  if (!props.disabled) emit('update:modelValue', JSON.stringify(graph.value, null, 2))
}
function beginNode(event: PointerEvent, n: any) {
  if (props.disabled || event.button !== 0) return
  selected.value = n.id
  selectedLink.value = -1
  dragging = { id: n.id, x: event.clientX, y: event.clientY, start: { ...pos(n) } }
  viewport.value?.setPointerCapture(event.pointerId)
}
function beginPan(event: PointerEvent) {
  if (event.button !== 0) return
  dragging = { x: event.clientX, y: event.clientY, pan: { ...pan.value } }
  viewport.value?.setPointerCapture(event.pointerId)
}
function move(event: PointerEvent) {
  if (!dragging) return
  const dx = event.clientX - dragging.x,
    dy = event.clientY - dragging.y
  if (dragging.id) {
    const n = graph.value.nodes.find((n: any) => n.id === dragging.id)
    if (n) {
      graph.value.positions ||= {}
      graph.value.positions[n.id] = {
        x: dragging.start.x + dx / zoom.value,
        y: dragging.start.y + dy / zoom.value,
      }
    }
  } else {
    pan.value = { x: dragging.pan.x + dx, y: dragging.pan.y + dy }
  }
}
function end() {
  if (dragging?.id) publish()
  dragging = undefined
}
function scale(value: number, anchor?: { x: number; y: number }) {
  const next = Math.min(2.5, Math.max(0.06, value))
  const point = anchor || {
    x: (viewport.value?.clientWidth || 600) / 2,
    y: (viewport.value?.clientHeight || 500) / 2,
  }
  const ratio = next / zoom.value
  pan.value = {
    x: point.x - (point.x - pan.value.x) * ratio,
    y: point.y - (point.y - pan.value.y) * ratio,
  }
  zoom.value = next
}
function wheel(event: WheelEvent) {
  const rect = viewport.value!.getBoundingClientRect()
  scale(zoom.value * Math.exp(-event.deltaY * 0.0015), {
    x: event.clientX - rect.left,
    y: event.clientY - rect.top,
  })
}
function fit() {
  if (!graph.value.nodes.length || !viewport.value) return
  const nodes = graph.value.nodes
  const left = Math.min(...nodes.map((n: any) => pos(n).x)),
    top = Math.min(...nodes.map((n: any) => pos(n).y)),
    right = Math.max(...nodes.map((n: any) => pos(n).x + 280)),
    bottom = Math.max(...nodes.map((n: any) => pos(n).y + 50 + rows(n) * 28))
  zoom.value = Math.max(
    0.06,
    Math.min(
      1,
      (viewport.value.clientWidth - 60) / (right - left),
      (viewport.value.clientHeight - 60) / (bottom - top)
    )
  )
  pan.value = { x: 30 - left * zoom.value, y: 30 - top * zoom.value }
}
function path(link: any) {
  const a = graph.value.nodes.find((n: any) => n.id === link.from),
    b = graph.value.nodes.find((n: any) => n.id === link.to)
  if (!a || !b) return ''
  const p = pos(a),
    q = pos(b),
    x = p.x + 280,
    y = p.y + 64 + link.from_slot * 28,
    tx = q.x,
    ty = q.y + 64 + Math.max(0, inputNames(b).indexOf(link.input)) * 28
  const d = Math.max(70, Math.abs(tx - x) / 2)
  return `M ${x} ${y} C ${x + d} ${y}, ${tx - d} ${ty}, ${tx} ${ty}`
}
function connect(n: any, key: string) {
  if (props.disabled || !connecting.value) return
  const source = connecting.value
  if (source.from === n.id) {
    notice.value = '同一节点不能连接自身'
    return
  }
  const seen = new Set<string>()
  function reaches(id: string): boolean {
    if (id === source.from) return true
    if (seen.has(id)) return false
    seen.add(id)
    return graph.value.links.filter((l: any) => l.from === id).some((l: any) => reaches(l.to))
  }
  if (reaches(n.id)) {
    notice.value = '这条连线会形成循环，请调整节点方向'
    return
  }
  const expected = metadata.value[n.class_type]?.input_types?.[key],
    provided = source.type
  if (expected && provided && expected !== '*' && provided !== '*' && expected !== provided) {
    notice.value = `端口类型不匹配：${provided} → ${expected}`
    return
  }
  graph.value.links = graph.value.links.filter((l: any) => !(l.to === n.id && l.input === key))
  graph.value.links.push({ from: source.from, from_slot: source.slot, to: n.id, input: key })
  connecting.value = undefined
  publish()
}
function disconnect(n: any, key: string) {
  if (props.disabled) return
  graph.value.links = graph.value.links.filter((l: any) => !(l.to === n.id && l.input === key))
  publish()
}
function selectWire(index: number) {
  selectedLink.value = index
  selected.value = ''
}
function removeSelection() {
  if (props.disabled) return
  if (selectedLink.value >= 0) {
    graph.value.links.splice(selectedLink.value, 1)
    selectedLink.value = -1
  } else if (node.value) {
    const id = node.value.id
    graph.value.nodes = graph.value.nodes.filter((n: any) => n.id !== id)
    graph.value.links = graph.value.links.filter((l: any) => l.to !== id && l.from !== id)
    delete graph.value.positions?.[id]
    selected.value = ''
  }
  publish()
}
async function search() {
  try {
    catalog.value = (
      await api('/api/workflows/node-types?q=' + encodeURIComponent(query.value) + '&limit=40')
    ).nodes
  } catch (e) {
    notice.value = String(e)
  }
}
function add(entry: any) {
  if (props.disabled) return
  const id = String(Math.max(0, ...graph.value.nodes.map((n: any) => Number(n.id) || 0)) + 1)
  const inputs = Object.fromEntries(
    entry.inputs.filter((i: any) => !i.link).map((i: any) => [i.name, i.default])
  )
  graph.value.nodes.push({
    id,
    class_type: entry.class_type,
    title: entry.name,
    inputs,
    input_names: entry.inputs.map((i: any) => i.name),
    pos: { x: (80 - pan.value.x) / zoom.value, y: (80 - pan.value.y) / zoom.value },
  })
  metadata.value[entry.class_type] = {
    ...entry,
    input_types: Object.fromEntries(entry.inputs.map((i: any) => [i.name, i.type])),
  }
  selected.value = id
  catalog.value = []
  publish()
}
function parameter(key: string, event: Event) {
  if (!node.value || props.disabled) return
  const old = node.value.inputs[key],
    value = (event.target as HTMLInputElement).value
  try {
    node.value.inputs[key] =
      typeof old === 'number'
        ? Number(value)
        : typeof old === 'boolean'
          ? value === 'true'
          : typeof old === 'object'
            ? JSON.parse(value)
            : value
    if (typeof node.value.inputs[key] === 'number' && !Number.isFinite(node.value.inputs[key]))
      throw new Error('需要有效数字')
    publish()
  } catch (e) {
    notice.value = String(e)
  }
}
onMounted(() => {
  void nextTick(fit)
  document.addEventListener('fullscreenchange', fullscreenChanged)
})
onUnmounted(() => document.removeEventListener('fullscreenchange', fullscreenChanged))
</script>
<template>
  <section
    ref="shell"
    class="workflow-visual graph-editor"
    :class="{ 'graph-fullscreen': fullscreen, 'inspector-hidden': !showInspector }"
    tabindex="0"
    @keydown="keys"
  >
    <div class="graph-toolbar">
      <div class="graph-toolbar-group">
        <button @click="fit" :title="uiText('快捷键 F')">{{ uiText('适应画布') }}</button>
        <button :aria-label="uiText('缩小画布')" @click="scale(zoom / 1.2)">−</button>
        <button class="graph-zoom" @click="scale(1)">{{ Math.round(zoom * 100) }}%</button>
        <button :aria-label="uiText('放大画布')" @click="scale(zoom * 1.2)">＋</button>
      </div>
      <div class="graph-toolbar-group">
        <span class="graph-stat">
          {{ graph.nodes.length }} {{ uiText('节点 ·') }} {{ graph.links.length }}
          {{ uiText('连线') }}
        </span>
        <button @click="showInspector = !showInspector">
          {{ showInspector ? uiText('收起面板') : uiText('展开面板') }}
        </button>
        <button @click="toggleFullscreen">
          {{ fullscreen ? uiText('退出全屏') : uiText('全屏画布') }}
        </button>
        <button class="primary" :disabled="disabled || saving" @click="emit('save')">
          {{ saving ? uiText('保存中…') : uiText('校验并保存') }}
        </button>
      </div>
    </div>
    <div class="graph-body">
      <p class="error" v-if="graphError">{{ graphError }}</p>
      <div
        ref="viewport"
        class="workflow-viewport"
        :aria-label="uiText('工作流画布')"
        @pointerdown.self="beginPan"
        @pointermove="move"
        @pointerup="end"
        @pointercancel="end"
        @wheel.prevent="wheel"
      >
        <div
          class="workflow-world"
          :style="{ transform: `translate(${pan.x}px,${pan.y}px) scale(${zoom})` }"
          @pointerdown.self="beginPan"
        >
          <svg class="workflow-wires">
            <path
              v-for="(link, i) in graph.links"
              :key="i"
              :d="path(link)"
              :class="{ chosen: selectedLink === i }"
              @pointerdown.stop="selectWire(Number(i))"
            />
          </svg>
          <article
            v-for="n in graph.nodes"
            :key="n.id"
            class="workflow-node"
            :data-node-id="n.id"
            :class="[{ chosen: selected === n.id }, 'node-' + kind(n)]"
            :style="{ left: pos(n).x + 'px', top: pos(n).y + 'px' }"
          >
            <header
              @pointerdown.stop="beginNode($event, n)"
              @click="
                () => {
                  selected = n.id
                  inspector = 'parameters'
                }
              "
            >
              <strong>{{ n.title || n.class_type }}</strong>
              <small>#{{ n.id }} · {{ n.class_type }}</small>
            </header>
            <div v-for="i in rows(n)" :key="i" class="workflow-port-row">
              <button
                v-if="inputNames(n)[i - 1]"
                class="input-port"
                :class="{
                  connected: graph.links.some(
                    (l: any) => l.to === n.id && l.input === inputNames(n)[i - 1]
                  ),
                }"
                :title="uiText('输入 ') + inputNames(n)[i - 1]"
                :disabled="disabled"
                @click.stop="connect(n, inputNames(n)[i - 1])"
                @dblclick.stop="disconnect(n, inputNames(n)[i - 1])"
              >
                ● {{ inputNames(n)[i - 1] }}
              </button>
              <span v-else></span>
              <button
                v-if="outputs(n)[i - 1]"
                class="output-port"
                :title="outputs(n)[i - 1].type"
                :disabled="disabled"
                @click.stop="connecting = { from: n.id, ...outputs(n)[i - 1] }"
              >
                {{ outputs(n)[i - 1].name }} ●
              </button>
            </div>
          </article>
        </div>
      </div>
      <aside v-if="showInspector" class="workflow-inspectors graph-inspector">
        <div class="graph-inspector-tabs">
          <button
            :class="{ selected: inspector === 'parameters' }"
            @click="inspector = 'parameters'"
          >
            {{ uiText('节点参数') }}
          </button>
          <button :class="{ selected: inspector === 'add' }" @click="inspector = 'add'">
            {{ uiText('添加节点') }}
          </button>
        </div>
        <section v-if="inspector === 'parameters'" class="form graph-inspector-section">
          <h4>{{ uiText('节点参数') }}{{ node ? ' · #' + node.id : '' }}</h4>
          <p v-if="!node">{{ uiText('点击节点标题选择') }}</p>
          <template v-if="node">
            <label>
              {{ uiText('显示名称') }}
              <input v-model="node.title" :disabled="disabled" @change="publish" />
            </label>
            <label v-for="(value, key) in node.inputs" :key="key">
              {{ key }}
              <select
                v-if="typeof value === 'boolean'"
                :value="String(value)"
                :disabled="disabled"
                @change="parameter(String(key), $event)"
              >
                <option value="true">true</option>
                <option value="false">false</option>
              </select>
              <textarea
                v-else
                :value="typeof value === 'object' ? JSON.stringify(value) : value"
                rows="2"
                :disabled="disabled"
                @change="parameter(String(key), $event)"
              />
            </label>
            <button class="danger" :disabled="disabled" @click="removeSelection">
              {{ uiText('删除所选节点') }}
            </button>
            <p v-if="!Object.keys(node.inputs || {}).length">
              {{ uiText('当前节点只有连线输入') }}
            </p>
          </template>
        </section>
        <section v-if="inspector === 'add'" class="form graph-inspector-section">
          <h4>{{ uiText('添加节点') }}</h4>
          <div class="actions">
            <input
              v-model="query"
              :aria-label="uiText('搜索节点')"
              :placeholder="uiText('模型、采样器、图片…')"
              @keydown.enter.prevent="search"
            />
            <button :disabled="disabled" @click="search">
              {{ uiText('搜索节点') }}
            </button>
          </div>
          <div class="node-search-results">
            <button v-for="e in catalog" :key="e.class_type" :disabled="disabled" @click="add(e)">
              {{ e.name }}
              <small>{{ e.category }} · {{ e.class_type }}</small>
            </button>
          </div>
        </section>
      </aside>
    </div>
    <footer class="graph-status">
      <span v-if="connecting">
        {{ uiText('正在连线：点击输入端口完成') }}
        <button @click="connecting = undefined">{{ uiText('取消连线') }}</button>
      </span>
      <span v-else>
        {{ uiText('拖拽标题移动节点 · 空白处平移 · 滚轮缩放 · 点击端口连线') }}
      </span>
      <span>
        {{ disabled ? uiText('只读模式') : dirty ? uiText('有未保存修改') : uiText('已保存') }}
        {{ uiText('· Ctrl/⌘ S 保存') }}
      </span>
    </footer>
  </section>
</template>
