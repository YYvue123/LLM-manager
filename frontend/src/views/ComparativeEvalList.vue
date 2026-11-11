<template>
  <div class="ce-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">人工评估</h2>
        <p class="page-desc">远程强模型与平台微调模型对比</p>
      </div>
      <div class="header-actions">
        <el-button v-if="userStore.hasPermission('model:comparative_eval')" type="primary" plain @click="loadData">
          刷新
        </el-button>
        <el-button
          v-if="userStore.hasPermission('model:comparative_eval')"
          type="primary"
          plain
          @click="remoteDialogVisible = true"
        >
          远程模型配置
        </el-button>
        <el-button
          v-if="userStore.hasPermission('model:comparative_eval')"
          type="primary"
          @click="openCreate"
        >
          <el-icon><Plus /></el-icon>
          新建任务
        </el-button>
      </div>
    </div>
    <el-card>
      <el-alert
        v-if="showHint"
        class="hint-alert"
        type="info"
        show-icon
        closable
        @close="dismissHint"
        title="典型对比：远程 API（如 GPT-4o）对照平台内已部署微调模型。绑定数据集后后台灌入；未绑定真实推理时回退模拟。「基线」对应 baseline，「微调侧」对应 finetuned。"
      />
      <div v-if="userStore.hasPermission('model:comparative_eval')" class="toolbar">
        <el-input
          v-model="listFilters.q"
          clearable
          placeholder="搜索任务名称"
          style="width: 220px"
        />
        <el-button type="primary" link @click="showMoreFilters = !showMoreFilters">
          {{ showMoreFilters ? '收起筛选' : extraFilterItems.length ? `更多筛选 (${extraFilterItems.length})` : '更多筛选' }}
        </el-button>
      </div>
      <div v-if="userStore.hasPermission('model:comparative_eval')" v-show="showMoreFilters" class="toolbar toolbar-more">
        <el-select
          v-model="listFilters.status"
          clearable
          placeholder="任务状态"
          style="width: 150px"
        >
          <el-option label="就绪" value="ready" />
          <el-option label="灌入/推理中" value="ingesting" />
          <el-option label="失败" value="failed" />
        </el-select>
        <el-select
          v-model="listFilters.dataset_id"
          clearable
          filterable
          placeholder="绑定数据集"
          style="width: 220px"
          :loading="filterDsLoading"
        >
          <el-option
            v-for="d in filterDatasetOptions"
            :key="'fd-' + d.id"
            :label="`${d.name} (#${d.id})`"
            :value="d.id"
          />
        </el-select>
        <el-button plain @click="resetListFilters">重置</el-button>
      </div>
      <ActiveFilterHint
        v-if="userStore.hasPermission('model:comparative_eval')"
        :visible="!showMoreFilters"
        :items="extraFilterItems"
        @remove="clearExtraFilter"
        @clear="clearExtraFilters"
      />
      <el-table v-loading="loading" :data="items" stripe>
        <template #empty>
          <span>暂无任务，将自动创建演示数据或点击新建</span>
        </template>
        <el-table-column prop="name" label="名称" min-width="160" show-overflow-tooltip />
        <el-table-column label="任务状态" width="130" align="center">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="双路就绪" width="120" align="center">
          <template #default="{ row }">
            <span v-if="row.sample_count">{{ row.dual_output_sample_count ?? 0 }} / {{ row.sample_count }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="数据集" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.dataset_name">{{ row.dataset_name }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="基线 / 待评估" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">
            <div class="small-stack">
              <span>基线: {{ row.baseline_display_name || '—' }}</span>
              <span v-if="row.finetuned_model_name">微调: {{ row.finetuned_model_name }}</span>
              <span v-else class="muted">微调: 未绑定记录</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="角色名" min-width="120">
          <template #default="{ row }">
            <el-tag v-for="m in row.model_names" :key="m" size="small" class="mr4">{{ m }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="样本 / 已评" width="110">
          <template #default="{ row }">{{ row.reviewed_sample_count }} / {{ row.sample_count }}</template>
        </el-table-column>
        <el-table-column label="评审进度" width="130">
          <template #default="{ row }">
            <el-progress :percentage="Math.round((row.review_progress || 0) * 100)" :stroke-width="6" />
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="170" />
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <div class="op-btns">
              <el-button link type="primary" size="small" @click="goWorkspace(row.id)">工作台</el-button>
              <el-button
                v-if="userStore.hasPermission('model:comparative_eval') && row.status === 'ingesting'"
                link
                type="warning"
                size="small"
                @click="stopTask(row)"
              >停止</el-button>
              <el-button link type="danger" size="small" @click="confirmDelete(row)">删除</el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="showCreate" title="新建对比评估任务" width="560px" destroy-on-close @opened="onCreateOpened">
      <el-form label-width="112px">
        <el-form-item label="名称" required>
          <el-input v-model="createForm.name" placeholder="例如：手册问答 A/B" />
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="createForm.description" type="textarea" rows="2" />
        </el-form-item>
        <el-form-item label="输出侧角色名">
          <el-select v-model="createForm.model_names" multiple filterable allow-create default-first-option style="width: 100%">
            <el-option label="baseline" value="baseline" />
            <el-option label="finetuned" value="finetuned" />
          </el-select>
          <div class="form-tip">与 eval_outputs.model_name 一致，用于双栏展示与裁判 A/B。</div>
        </el-form-item>
        <el-divider content-position="left">与平台数据打通（可选）</el-divider>
        <el-form-item label="评估数据集">
          <el-select
            v-model="createForm.dataset_id"
            clearable
            filterable
            placeholder="不选则创建空任务"
            style="width: 100%"
            :loading="optionsLoading"
          >
            <el-option v-for="d in datasetOptions" :key="d.id" :label="`${d.name} (#${d.id})`" :value="d.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="基线来源">
          <el-radio-group v-model="createForm.baseline_source">
            <el-radio label="remote">远程大模型（推荐）</el-radio>
            <el-radio label="platform">平台内微调模型</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="createForm.baseline_source === 'remote'" label="远程配置">
          <el-select
            v-model="createForm.remote_llm_config_id"
            clearable
            filterable
            placeholder="可选：已保存的 OpenAI 兼容接口"
            style="width: 100%"
            :loading="optionsLoading"
          >
            <el-option v-for="c in remoteConfigOptions" :key="c.id" :label="c.name" :value="c.id" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="createForm.baseline_source === 'remote'" label="远程基线名称">
          <el-input
            v-model="createForm.remote_reference_label"
            placeholder="展示名；若已选远程配置可留空以沿用配置名称"
          />
        </el-form-item>
        <el-form-item v-else label="基线微调模型">
          <el-select
            v-model="createForm.baseline_model_id"
            clearable
            filterable
            placeholder="选择平台内作为基线的微调模型"
            style="width: 100%"
            :loading="optionsLoading"
          >
            <el-option v-for="m in modelOptions" :key="'b-' + m.id" :label="`${m.name} (#${m.id})`" :value="m.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="待评估微调模型">
          <el-select
            v-model="createForm.finetuned_model_id"
            clearable
            filterable
            placeholder="可选，需已部署才会调用真实推理"
            style="width: 100%"
            :loading="optionsLoading"
          >
            <el-option v-for="m in modelOptions" :key="'f-' + m.id" :label="`${m.name} (#${m.id})`" :value="m.id" />
          </el-select>
        </el-form-item>
        <template v-if="createForm.dataset_id">
          <el-form-item label="最大样本数">
            <el-input-number v-model="createForm.max_samples" :min="1" :max="500" />
          </el-form-item>
          <el-form-item label="Prompt 字段">
            <el-input v-model="createForm.prompt_field" placeholder="如 instruction / question" />
          </el-form-item>
          <el-form-item label="参考答案字段">
            <el-input v-model="createForm.target_field" placeholder="如 output / answer" />
          </el-form-item>
          <el-form-item label="图片 URL 字段">
            <el-input v-model="createForm.image_field" clearable placeholder="可选，多模态 JSON 用" />
          </el-form-item>
          <el-form-item label="生成模型输出">
            <el-switch v-model="createForm.run_mock_inference" />
            <span class="form-tip">开启后优先调用已部署模型 / 远程配置；两者都不可用时才使用模拟输出。关闭则只灌入样本。</span>
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="showCreate = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="submitCreate">创建</el-button>
      </template>
    </el-dialog>

    <RemoteLlmConfigDialog v-model="remoteDialogVisible" @changed="loadRemoteConfigOptions" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { comparativeEvalApi, datasetsApi, modelsApi } from '@/api'
import RemoteLlmConfigDialog from '@/components/RemoteLlmConfigDialog.vue'
import ActiveFilterHint from '@/components/ActiveFilterHint.vue'

const router = useRouter()
const userStore = useUserStore()
const loading = ref(false)
const items = ref([])
const showCreate = ref(false)
const creating = ref(false)
const optionsLoading = ref(false)
const datasetOptions = ref([])
const modelOptions = ref([])
const remoteConfigOptions = ref([])
const remoteDialogVisible = ref(false)
const filterDatasetOptions = ref([])
const filterDsLoading = ref(false)
const listFilters = ref({
  status: null,
  dataset_id: null,
  q: ''
})
const showMoreFilters = ref(false)
const listReady = ref(false)
let searchTimer = null

const extraFilterItems = computed(() => {
  const items = []
  if (listFilters.value.status) {
    items.push({ key: 'status', label: '任务状态', text: statusLabel(listFilters.value.status) })
  }
  if (listFilters.value.dataset_id != null) {
    const ds = filterDatasetOptions.value.find((d) => d.id === listFilters.value.dataset_id)
    items.push({
      key: 'dataset',
      label: '绑定数据集',
      text: ds ? `${ds.name} (#${ds.id})` : `#${listFilters.value.dataset_id}`
    })
  }
  return items
})

function clearExtraFilter(key) {
  if (key === 'status') listFilters.value.status = null
  else if (key === 'dataset') listFilters.value.dataset_id = null
}

function clearExtraFilters() {
  listFilters.value.status = null
  listFilters.value.dataset_id = null
}
const HINT_KEY = 'llm_ce_hint_dismissed'
const showHint = ref(localStorage.getItem(HINT_KEY) !== '1')

function dismissHint() {
  showHint.value = false
  localStorage.setItem(HINT_KEY, '1')
}

const defaultCreateForm = () => ({
  name: '',
  description: '',
  model_names: ['baseline', 'finetuned'],
  dataset_id: null,
  baseline_source: 'remote',
  remote_llm_config_id: null,
  remote_reference_label: '远程大模型 (Mock)',
  baseline_model_id: null,
  finetuned_model_id: null,
  max_samples: 100,
  prompt_field: 'instruction',
  target_field: 'output',
  image_field: '',
  run_mock_inference: true
})

const createForm = ref(defaultCreateForm())

/** @type {ReturnType<typeof setInterval> | null} */
let listPollTimer = null

function statusLabel(st) {
  const m = { ready: '就绪', ingesting: '灌入/推理中', failed: '失败' }
  return m[st] || st || '—'
}

function statusTagType(st) {
  if (st === 'ingesting') return 'warning'
  if (st === 'failed') return 'danger'
  return 'success'
}

function clearListPoll() {
  if (listPollTimer != null) {
    clearInterval(listPollTimer)
    listPollTimer = null
  }
}

function syncListPoll() {
  const need = (items.value || []).some((x) => x.status === 'ingesting')
  if (need && listPollTimer == null) {
    listPollTimer = setInterval(() => loadData(true), 2800)
  } else if (!need) {
    clearListPoll()
  }
}

function buildListParams() {
  const p = {}
  if (listFilters.value.status != null && listFilters.value.status !== '') {
    p.status = listFilters.value.status
  }
  if (listFilters.value.dataset_id != null && listFilters.value.dataset_id !== '') {
    p.dataset_id = listFilters.value.dataset_id
  }
  const qq = (listFilters.value.q || '').trim()
  if (qq) p.q = qq
  return p
}

function resetListFilters() {
  listFilters.value = { status: null, dataset_id: null, q: '' }
}

async function loadDatasetFilterOptions() {
  filterDsLoading.value = true
  try {
    const ds = await datasetsApi.list({ page: 1, page_size: 200 })
    filterDatasetOptions.value = ds.items || []
  } catch {
    filterDatasetOptions.value = []
  } finally {
    filterDsLoading.value = false
  }
}

async function loadData(silent = false) {
  if (!silent) loading.value = true
  try {
    const res = await comparativeEvalApi.listTasks(buildListParams())
    items.value = res.items || []
    syncListPoll()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '加载失败')
  } finally {
    if (!silent) loading.value = false
  }
}

async function stopTask(row) {
  try {
    await ElMessageBox.confirm(
      `确定停止「${row.name}」的灌入吗？已完成的样本会保留。`,
      '停止灌入',
      { type: 'warning', confirmButtonText: '停止', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    const res = await comparativeEvalApi.stopTask(row.id)
    ElMessage.success(res?.message || '评估已终止')
    await loadData()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.response?.data?.message || '停止失败')
  }
}

async function confirmDelete(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除对比评估任务「${row.name}」吗？将一并删除样本、模型输出、LLM 裁判与人工评审，且不可恢复。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    await comparativeEvalApi.deleteTask(row.id)
    ElMessage.success('已删除')
    await loadData()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '删除失败')
  }
}

async function loadRemoteConfigOptions() {
  try {
    const res = await comparativeEvalApi.listRemoteLlmConfigs()
    remoteConfigOptions.value = res.items || []
  } catch {
    remoteConfigOptions.value = []
  }
}

async function loadOptions() {
  optionsLoading.value = true
  try {
    const [ds, ms] = await Promise.all([
      datasetsApi.list({ page: 1, page_size: 200 }),
      modelsApi.list({ page: 1, page_size: 200 }),
      loadRemoteConfigOptions()
    ])
    datasetOptions.value = ds.items || []
    modelOptions.value = ms.items || []
  } catch (e) {
    datasetOptions.value = []
    modelOptions.value = []
    ElMessage.error(
      e.response?.data?.detail ||
        '加载数据集或微调模型列表失败，请确认账号具备「数据集列表」「微调模型列表」权限'
    )
  } finally {
    optionsLoading.value = false
  }
}

function goWorkspace(id) {
  router.push({ name: 'ComparativeEvalWorkspace', params: { taskId: id } })
}

function openCreate() {
  createForm.value = defaultCreateForm()
  showCreate.value = true
}

function onCreateOpened() {
  loadOptions()
}

async function submitCreate() {
  if (!createForm.value.name?.trim()) {
    ElMessage.warning('请填写名称')
    return
  }
  if ((createForm.value.model_names || []).length < 2) {
    ElMessage.warning('至少两个模型名')
    return
  }
  if (createForm.value.baseline_source === 'platform') {
    if (!createForm.value.baseline_model_id) {
      ElMessage.warning('请选择作为基线的微调模型，或改选「远程大模型」')
      return
    }
  }
  if (
    createForm.value.baseline_model_id &&
    createForm.value.finetuned_model_id &&
    createForm.value.baseline_model_id === createForm.value.finetuned_model_id
  ) {
    ElMessage.warning('基线与待评估不能选同一条微调模型记录')
    return
  }
  creating.value = true
  try {
    const payload = {
      name: createForm.value.name.trim(),
      description: createForm.value.description || '',
      model_names: createForm.value.model_names,
      baseline_model_id:
        createForm.value.baseline_source === 'platform' ? createForm.value.baseline_model_id : null,
      finetuned_model_id: createForm.value.finetuned_model_id || null
    }
    if (createForm.value.baseline_source === 'remote') {
      const t = (createForm.value.remote_reference_label || '').trim()
      if (t) payload.remote_reference_label = t
      if (createForm.value.remote_llm_config_id != null) {
        payload.remote_llm_config_id = createForm.value.remote_llm_config_id
      }
    }
    if (createForm.value.dataset_id) {
      payload.dataset_id = createForm.value.dataset_id
      payload.ingest = {
        prompt_field: createForm.value.prompt_field || 'instruction',
        target_field: createForm.value.target_field || 'output',
        image_field: createForm.value.image_field?.trim() || null,
        max_samples: createForm.value.max_samples,
        run_mock_inference: createForm.value.run_mock_inference
      }
    }
    const data = await comparativeEvalApi.createTask(payload)
    if (data.status === 'ingesting' || data.ingest_queued) {
      ElMessage.success('任务已创建，正在后台灌入样本与 Mock 推理，列表将自动刷新状态')
    } else if (data.ingest_result) {
      ElMessage.success(`已创建并灌入 ${data.ingest_result.sample_count} 条样本`)
    } else {
      ElMessage.success('已创建')
    }
    showCreate.value = false
    await loadData()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '创建失败')
  } finally {
    creating.value = false
  }
}

onMounted(async () => {
  await loadDatasetFilterOptions()
  await loadData()
  listReady.value = true
})
onUnmounted(clearListPoll)

watch(
  () => [listFilters.value.status, listFilters.value.dataset_id],
  () => {
    if (!listReady.value) return
    loadData()
  }
)
watch(
  () => listFilters.value.q,
  () => {
    if (!listReady.value) return
    clearTimeout(searchTimer)
    searchTimer = setTimeout(() => loadData(), 300)
  }
)
</script>

<style scoped>
.ce-page {
  padding: 0;
}
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.page-title {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
}
.header-actions {
  display: flex;
  gap: 8px;
}
.hint-alert {
  margin-bottom: 12px;
}
.mr4 {
  margin-right: 4px;
}
.muted {
  color: var(--el-text-color-placeholder);
}
.small-stack {
  display: flex;
  flex-direction: column;
  font-size: 12px;
  line-height: 1.4;
}
.form-tip {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-top: 4px;
  line-height: 1.4;
}
</style>
