<script setup lang="ts">
import { uiText } from '../i18n'
import { computed, onMounted, ref, watch } from 'vue'
import { routeParams, setRouteParam } from '../route_context'
import { api, action, notice } from '../api'
import WorkflowCanvas from './WorkflowCanvas.vue'
import PaginationBar from './PaginationBar.vue'
import ModalDialog from './ModalDialog.vue'
defineProps<{ busy: boolean; initialTab?: string }>()
const emit = defineEmits<{ refresh: [] }>()
const entries = ref<any[]>([]),
  selected = ref<any>(),
  detail = ref<any>(),
  content = ref(''),
  baseline = ref(''),
  targets = ref<string[]>([]),
  catalog = ref<any>(),
  query = ref(''),
  listPage = ref(1),
  pageSize = ref(10),
  panel = ref('apply'),
  pending = ref(false),
  creating = ref(false),
  workflowName = ref(''),
  graphImport = ref(''),
  deleting = ref(false)
const dirty = computed(() => content.value !== baseline.value)
const filtered = computed(() =>
  entries.value.filter((e) =>
    (e.title + ' ' + e.id).toLowerCase().includes(query.value.toLowerCase())
  )
)
const visible = computed(() =>
  filtered.value.slice((listPage.value - 1) * pageSize.value, listPage.value * pageSize.value)
)
async function load() {
  try {
    catalog.value = await api('/api/workflows')
    entries.value = catalog.value.workflows || []
    const entry =
      entries.value.find((e) => e.id === routeParams.value.get('workflow')) ||
      entries.value.find((e) => e.id.includes('qwen_image_2.1_turbo_t2i')) ||
      entries.value[0]
    if (entry) await open(entry)
  } catch (e) {
    notice.value = String(e)
  }
}
async function open(entry: any) {
  try {
    const data = await api('/api/workflows/detail?id=' + encodeURIComponent(entry.id))
    selected.value = entry
    detail.value = data
    targets.value = data.active_targets || []
    content.value = JSON.stringify(
      {
        nodes: data.nodes,
        links: data.links,
        positions: Object.fromEntries(data.nodes.map((n: any) => [n.id, n.pos])),
      },
      null,
      2
    )
    baseline.value = content.value
    setRouteParam('workflow', entry.id)
  } catch (e) {
    notice.value = String(e)
  }
}
async function save() {
  if (pending.value || !selected.value) return
  pending.value = true
  try {
    if (
      await action('/api/workflows/save', {
        id: selected.value.id,
        ...JSON.parse(content.value),
      })
    ) {
      baseline.value = content.value
      emit('refresh')
    }
  } catch (e) {
    notice.value = String(e)
  } finally {
    pending.value = false
  }
}
async function restore() {
  if (await action('/api/workflows/restore', { id: selected.value.id })) await open(selected.value)
}
async function create() {
  const data = await action('/api/workflows/create', {
    name: workflowName.value,
    mode: graphImport.value.trim() ? 'json' : 'duplicate',
    graph_json: graphImport.value,
    base_id: selected.value?.id,
  })
  if (data) {
    creating.value = false
    workflowName.value = ''
    graphImport.value = ''
    await load()
  }
}
async function remove() {
  if (await action('/api/workflows/delete', { id: selected.value.id })) {
    deleting.value = false
    setRouteParam('workflow', '')
    await load()
  }
}
watch(
  () => routeParams.value.get('workflow'),
  (id) => {
    if (id && id !== selected.value?.id) {
      const row = entries.value.find((e) => e.id === id)
      if (row) void open(row)
    }
  }
)
onMounted(load)
</script>
<template>
  <div class="section-head">
    <div>
      <h2>{{ uiText('工作流') }}</h2>
      <p>{{ uiText('编排节点、调整生成参数，并管理各步骤使用的工作流。') }}</p>
    </div>
    <div class="actions">
      <button @click="load">{{ uiText('刷新') }}</button>
      <button class="primary" :disabled="busy" @click="creating = true">
        {{ uiText('导入 / 新建工作流') }}
      </button>
    </div>
  </div>
  <div class="workflow-shell">
    <aside class="panel workflow-library">
      <div class="workflow-library-title">
        <strong>{{ uiText('工作流库') }}</strong>
        <span class="pill">{{ entries.length }}</span>
      </div>
      <input
        :aria-label="uiText('搜索工作流')"
        :placeholder="uiText('搜索名称或编号')"
        v-model="query"
        @input="listPage = 1"
      />
      <div class="workflow-library-items">
        <button
          v-for="e in visible"
          :key="e.id"
          :data-entry-id="e.id"
          :class="{ selected: selected?.id === e.id }"
          @click="open(e)"
        >
          <strong>{{ e.title || e.name || e.id }}</strong>
          <small>
            {{ e.id.startsWith('default:') ? uiText('内置') : uiText('自定义') }} ·
            {{ e.id.split(':').slice(1).join(':') }}
          </small>
        </button>
        <p v-if="!visible.length" class="muted">{{ uiText('暂无匹配工作流') }}</p>
      </div>
      <PaginationBar
        v-model:page="listPage"
        v-model:page-size="pageSize"
        :total="filtered.length"
      />
    </aside>
    <section v-if="detail" class="workflow-main">
      <div class="workflow-heading">
        <div>
          <h3>{{ selected.title || selected.name }}</h3>
          <small>{{ selected.id }}</small>
        </div>
        <span class="pill" :class="dirty ? 'running' : ''">
          {{ dirty ? uiText('有未保存修改') : uiText('已保存') }}
        </span>
      </div>
      <WorkflowCanvas
        :key="selected.id"
        v-model="content"
        :node-info="detail.node_info"
        :disabled="busy"
        :saving="pending"
        :dirty="dirty"
        @save="save"
      />
      <section class="panel workflow-settings">
        <div class="settings-tabs">
          <button
            v-for="[id, label] in [
              ['apply', '应用设置'],
              ['doc', '说明文档'],
              ['json', '高级 JSON'],
            ]"
            :key="id"
            :class="{ selected: panel === id }"
            @click="panel = id"
          >
            {{ uiText(label) }}
          </button>
        </div>
        <div v-if="panel === 'apply'" class="workflow-application">
          <div>
            <h4>{{ uiText('应用到生成步骤') }}</h4>
            <p class="muted">{{ uiText('选择这份工作流负责的生成环节。') }}</p>
            <div class="workflow-targets">
              <label v-for="t in catalog.targets" :key="t.id">
                <input type="checkbox" v-model="targets" :value="t.id" :disabled="busy" />
                {{ t.name }}
              </label>
            </div>
            <p v-if="!detail.applicable" class="muted">{{ detail.apply_reason }}</p>
          </div>
          <div class="workflow-settings-actions">
            <button
              class="primary"
              :disabled="busy || !detail.applicable || !targets.length"
              @click="action('/api/workflows/apply', { id: selected.id, targets })"
            >
              {{ uiText('应用到所选步骤') }}
            </button>
            <button :disabled="busy" @click="restore">
              {{ uiText('恢复工作流') }}
            </button>
            <button class="danger" v-if="!detail.default" :disabled="busy" @click="deleting = true">
              {{ uiText('删除工作流') }}
            </button>
          </div>
        </div>
        <form
          v-if="panel === 'doc'"
          class="form"
          @submit.prevent="action('/api/workflows/doc', { id: selected.id, content: detail.doc })"
        >
          <label>
            {{ uiText('工作流说明') }}
            <textarea v-model="detail.doc" rows="8" :disabled="busy" />
          </label>
          <div class="actions">
            <button class="primary" :disabled="busy">{{ uiText('保存说明') }}</button>
          </div>
        </form>
        <div v-if="panel === 'json'" class="form">
          <label>
            {{ uiText('节点与连线 JSON') }}
            <textarea
              :aria-label="uiText('工作流图JSON')"
              v-model="content"
              rows="16"
              :disabled="busy"
              spellcheck="false"
            />
          </label>
          <div class="actions">
            <button class="primary" :disabled="busy || pending" @click="save">
              {{ uiText('校验并保存') }}
            </button>
          </div>
        </div>
      </section>
    </section>
    <section v-else class="panel empty">{{ uiText('选择一份工作流开始编辑。') }}</section>
  </div>
  <ModalDialog :open="creating" class="editor-dialog" @close="creating = false">
    <form class="form" @submit.prevent="create">
      <h3>{{ uiText('导入 / 新建工作流') }}</h3>
      <label>
        {{ uiText('工作流名称') }}
        <input v-model="workflowName" required />
      </label>
      <label>
        ComfyUI API JSON
        <textarea
          v-model="graphImport"
          rows="10"
          :placeholder="uiText('粘贴 API 格式；留空将复制当前工作流')"
        />
      </label>
      <button
        class="primary"
        :disabled="busy || !workflowName || (!selected && !graphImport.trim())"
      >
        {{ uiText('创建工作流') }}
      </button>
    </form>
  </ModalDialog>
  <ModalDialog :open="deleting" class="delete-task-dialog" @close="deleting = false">
    <h3>{{ uiText('确认删除这份工作流吗？') }}</h3>
    <button class="danger" @click="remove">{{ uiText('确认删除') }}</button>
  </ModalDialog>
</template>
