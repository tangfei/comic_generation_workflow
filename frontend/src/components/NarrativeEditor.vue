<script setup lang="ts">
import { uiText } from '../i18n'
import { routeString } from '../route_context'
import { orderCharacters } from '../character_order'
import ModalDialog from './ModalDialog.vue'
import { routeParams, setRouteParam } from '../route_context'
import PaginationBar from './PaginationBar.vue'
import { computed, ref, watch } from 'vue'
import { action } from '../api'
const props = defineProps<{ project: any; busy: boolean }>()
const emit = defineEmits<{ refresh: [] }>()
const tab = ref(routeParams.value.get('tab') || 'characters'),
  query = routeString('q'),
  page = ref(1),
  editing = ref<any>(),
  summary = ref(''),
  plotline = ref(''),
  pending = ref(false)
watch(
  () => props.project,
  (p) => {
    if (!editing.value) {
      summary.value = p.summary
      plotline.value = p.plotline
    }
  },
  { immediate: true }
)
const source = computed(() =>
  tab.value === 'characters'
    ? orderCharacters(props.project.characters)
    : tab.value === 'scenes'
      ? props.project.scenes
      : props.project.continuous_cells
)
const filtered = computed(() =>
  [...(source.value || [])]
    .filter((r: any) => JSON.stringify(r).toLowerCase().includes(query.value.toLowerCase()))
    .sort((a: any, b: any) =>
      tab.value === 'cells' || tab.value === 'characters'
        ? 0
        : String(b.created_at || '').localeCompare(String(a.created_at || ''))
    )
)
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize.value)))
const rows = computed(() =>
  filtered.value.slice(
    (Math.min(page.value, pages.value) - 1) * pageSize.value,
    Math.min(page.value, pages.value) * pageSize.value
  )
)
function select(id: string) {
  tab.value = id
  setRouteParam('tab', id)
  page.value = 1
  query.value = ''
  editing.value = undefined
}
function open(row: any) {
  editing.value = JSON.parse(JSON.stringify(row))
}
async function save() {
  if (pending.value) return
  pending.value = true
  try {
    let data: any
    if (tab.value === 'characters')
      data = await action('/api/character/update', {
        id: editing.value.id,
        name: editing.value.name,
        age: editing.value.age,
        gender: editing.value.gender,
        identity: editing.value.identity,
        personality: editing.value.personality,
        role: editing.value.role,
      })
    else if (tab.value === 'scenes')
      data = await action('/api/analysis/save', {
        scenes: props.project.scenes.map((r: any) =>
          r.id === editing.value.id ? editing.value : r
        ),
      })
    else
      data = await action('/api/refine/save', {
        cells: props.project.continuous_cells.map((r: any) =>
          r.cell === editing.value.cell ? editing.value : r
        ),
      })
    if (data) {
      editing.value = undefined
      emit('refresh')
    }
  } finally {
    pending.value = false
  }
}
async function saveSummary() {
  if (await action('/api/analysis/save', { summary: summary.value, plotline: plotline.value }))
    emit('refresh')
}

const pageSize = ref(20)
</script>
<template>
  <div class="section-head">
    <div>
      <h2>{{ uiText('分析与故事板') }}</h2>
      <p>{{ uiText('统一管理人物档案、场景与本章故事节拍。') }}</p>
    </div>
  </div>
  <div class="settings-tabs">
    <button :class="{ selected: tab === 'summary' }" @click="select('summary')">
      {{ uiText('梗概与情节') }}
    </button>
    <button :class="{ selected: tab === 'characters' }" @click="select('characters')">
      {{ uiText('人物身份与年龄 ·') }} {{ project.characters.length }}
    </button>
    <button :class="{ selected: tab === 'scenes' }" @click="select('scenes')">
      {{ uiText('场景档案 ·') }} {{ project.scenes.length }}
    </button>
    <button
      v-if="project.project_kind !== 'book'"
      :class="{ selected: tab === 'cells' }"
      @click="select('cells')"
    >
      {{ uiText('本章故事板 ·') }} {{ project.continuous_cells.length }}
    </button>
  </div>
  <form v-if="tab === 'summary'" class="panel form" @submit.prevent="saveSummary">
    <label>
      {{ uiText('梗概') }}
      <textarea v-model="summary" rows="6" :disabled="busy" />
    </label>
    <label>
      {{ uiText('情节线') }}
      <textarea v-model="plotline" rows="6" :disabled="busy" />
    </label>
    <button class="primary" :disabled="busy">{{ uiText('保存梗概与情节') }}</button>
  </form>
  <template v-else>
    <div class="panel list-toolbar">
      <input
        :aria-label="uiText('搜索分析条目')"
        :placeholder="uiText('搜索姓名、身份、场景或故事节拍')"
        v-model="query"
        @input="page = 1"
      />
    </div>
    <div class="panel table-scroll">
      <table class="task-table analysis-table">
        <thead>
          <tr v-if="tab === 'characters'">
            <th>{{ uiText('姓名') }}</th>
            <th>{{ uiText('性别') }}</th>
            <th>{{ uiText('年龄') }}</th>
            <th>{{ uiText('身份') }}</th>
            <th>{{ uiText('创建时间') }}</th>
            <th>{{ uiText('操作') }}</th>
          </tr>
          <tr v-else-if="tab === 'scenes'">
            <th>{{ uiText('场景') }}</th>
            <th>{{ uiText('特征') }}</th>
            <th>{{ uiText('氛围') }}</th>
            <th>{{ uiText('创建时间') }}</th>
            <th>{{ uiText('操作') }}</th>
          </tr>
          <tr v-else>
            <th>{{ uiText('节拍') }}</th>
            <th>{{ uiText('动作') }}</th>
            <th>{{ uiText('原文依据') }}</th>
            <th>{{ uiText('操作') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in rows" :key="r.id || r.cell">
            <template v-if="tab === 'characters'">
              <td>
                <strong>{{ r.name }}</strong>
              </td>
              <td>{{ r.gender || '—' }}</td>
              <td>{{ r.age || '—' }}</td>
              <td>{{ r.identity || '—' }}</td>
              <td>{{ r.created_at || '—' }}</td>
            </template>
            <template v-else-if="tab === 'scenes'">
              <td>{{ r.name }}</td>
              <td>{{ r.features }}</td>
              <td>{{ r.atmosphere }}</td>
              <td>{{ r.created_at || '—' }}</td>
            </template>
            <template v-else>
              <td>{{ r.cell }} · {{ r.shot_type }}</td>
              <td>{{ r.subject_action }}</td>
              <td>{{ r.quote }}</td>
            </template>
            <td>
              <button @click="open(r)">
                {{ busy ? uiText('查看') : uiText('编辑') }}
              </button>
            </td>
          </tr>
          <tr v-if="!rows.length">
            <td colspan="5" class="empty">{{ uiText('暂无匹配条目') }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <PaginationBar
      v-model:page="page"
      v-model:page-size="pageSize"
      :total="filtered.length"
      :pages="pages"
    />
  </template>
  <ModalDialog :open="!!editing" class="editor-dialog" @close="editing = undefined">
    <form v-if="editing" class="form" @submit.prevent="save">
      <div class="section-head">
        <h3>
          {{
            tab === 'characters'
              ? uiText('人物档案')
              : tab === 'scenes'
                ? uiText('场景档案')
                : uiText('故事板节拍')
          }}
        </h3>
      </div>
      <fieldset :disabled="busy || pending" class="form">
        <template v-if="tab === 'characters'">
          <div class="two-column">
            <label>
              {{ uiText('姓名') }}
              <input v-model="editing.name" required />
            </label>
            <label>
              {{ uiText('年龄') }}
              <input v-model="editing.age" />
            </label>
            <label>
              {{ uiText('性别') }}
              <input v-model="editing.gender" />
            </label>
            <label>
              {{ uiText('角色定位') }}
              <input v-model="editing.role" />
            </label>
          </div>
          <label>
            {{ uiText('身份') }}
            <textarea v-model="editing.identity" rows="3" />
          </label>
          <label>
            {{ uiText('性格') }}
            <textarea v-model="editing.personality" rows="3" />
          </label>
        </template>
        <template v-else-if="tab === 'scenes'">
          <label>
            {{ uiText('场景名称') }}
            <input v-model="editing.name" required />
          </label>
          <label>
            {{ uiText('场景特征') }}
            <textarea v-model="editing.features" rows="5" />
          </label>
          <label>
            {{ uiText('氛围') }}
            <input v-model="editing.atmosphere" />
          </label>
        </template>
        <template v-else>
          <label>
            {{ uiText('主体与动作') }}
            <textarea v-model="editing.subject_action" rows="4" />
          </label>
          <label>
            {{ uiText('原文依据') }}
            <textarea v-model="editing.quote" rows="4" />
          </label>
          <label>
            {{ uiText('情绪') }}
            <input v-model="editing.emotion" />
          </label>
          <label>
            {{ uiText('场景') }}
            <input v-model="editing.scene" />
          </label>
        </template>
        <button class="primary">{{ uiText('保存修改') }}</button>
      </fieldset>
    </form>
  </ModalDialog>
</template>
