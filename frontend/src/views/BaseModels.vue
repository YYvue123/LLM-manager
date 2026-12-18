<template>
  <div class="base-models-page">
    <div class="page-header" style="justify-content: flex-end; gap: 12px">
      <el-button v-if="userStore.hasPermission('base_model:create')" type="primary" @click="openCreate">
        <el-icon><Plus /></el-icon>
        添加基础模型
      </el-button>
    </div>
    <el-card>
      <div class="toolbar">
        <el-input
          v-model="search"
          placeholder="搜索名称、描述或来源路径"
          clearable
          style="width: 240px"
        />
        <el-button type="primary" link @click="showMoreFilters = !showMoreFilters">
          {{ showMoreFilters ? '收起筛选' : extraFilterItems.length ? `更多筛选 (${extraFilterItems.length})` : '更多筛选' }}
        </el-button>
      </div>
      <div v-show="showMoreFilters" class="toolbar toolbar-more">
        <el-input
          v-model="versionFilter"
          placeholder="版本关键词"
          clearable
          style="width: 140px"
        />
        <el-select v-model="creatorFilter" placeholder="创建人" clearable style="width: 120px">
          <el-option label="全部" :value="null" />
          <el-option v-for="u in creatorOptions" :key="u.id" :label="u.username" :value="u.id" />
        </el-select>
        <el-date-picker v-model="createdAtRange" type="daterange" range-separator="至" start-placeholder="创建时间起" end-placeholder="创建时间止" value-format="YYYY-MM-DD" clearable style="width: 240px" />
        <el-select v-model="sortBy" placeholder="排序" style="width: 130px">
          <el-option label="创建时间" value="created_at" />
          <el-option label="名称" value="name" />
          <el-option label="版本" value="version" />
          <el-option label="大小(GB)" value="size_gb" />
        </el-select>
        <el-select v-model="sortOrder" placeholder="方向" style="width: 90px">
          <el-option label="倒序" value="desc" />
          <el-option label="正序" value="asc" />
        </el-select>
      </div>
      <ActiveFilterHint
        :visible="!showMoreFilters"
        :items="extraFilterItems"
        @remove="clearExtraFilter"
        @clear="clearExtraFilters"
      />
      <el-table v-loading="loading" :data="items" stripe @sort-change="onSortChange">
        <template #empty>
          <EmptyState type="base_model" action-text="添加基础模型" :show-action="userStore.hasPermission('base_model:create')" @action="openCreate" />
        </template>
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="name" label="名称" min-width="160" sortable="custom" />
        <el-table-column prop="source_path" label="来源路径" min-width="200" />
        <el-table-column prop="version" label="版本" width="100" sortable="custom" />
        <el-table-column prop="size_gb" label="大小(GB)" width="100" sortable="custom" />
        <el-table-column prop="description" label="描述" min-width="150" show-overflow-tooltip />
        <el-table-column prop="created_at" label="创建时间" width="180" sortable="custom">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="created_by_username" label="创建人" width="100">
          <template #default="{ row }">{{ row.created_by_username || '-' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <div class="op-btns">
              <el-button link type="primary" size="small" @click="openDetail(row.id)">查看</el-button>
              <el-button v-if="userStore.hasPermission('base_model:edit')" link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
              <el-popconfirm
                v-if="userStore.hasPermission('base_model:delete')"
                title="确定要删除该基础模型吗？"
                confirm-button-text="删除"
                cancel-button-text="取消"
                @confirm="confirmDeleteById(row.id)"
              >
                <template #reference>
                  <el-button link type="danger" size="small">删除</el-button>
                </template>
              </el-popconfirm>
            </div>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :total="total"
        :page-sizes="[10, 20, 50, 100, 200, 500]"
        layout="total, sizes, prev, pager, next"
        class="pagination"
        @change="loadData"
      />
    </el-card>

    <!-- 新增/编辑弹窗 -->
    <el-dialog v-model="showForm" :title="formMode === 'create' ? '添加基础模型' : '编辑基础模型'" width="520px" @close="resetForm">
      <el-form ref="formRef" :model="form" :rules="formRules" label-width="100px">
        <el-form-item label="名称" prop="name">
          <el-select v-if="formMode === 'create'" v-model="selectedCandidateKey" placeholder="请先扫描并选择真实模型" filterable style="width: 100%" @change="handleCandidateChange">
            <el-option
              v-for="c in scanCandidates"
              :key="candidateKey(c)"
              :label="`${c.display_name || c.name} (${c.source_path || '-'})${c.exists === false ? ' · 路径不存在' : ''}`"
              :value="candidateKey(c)"
            />
          </el-select>
          <el-input v-else v-model="form.name" placeholder="如 Qwen2-7B" :disabled="true" />
        </el-form-item>
        <el-form-item label="来源路径" prop="source_path">
          <el-input v-model="form.source_path" placeholder="真实部署配置中的路径" :disabled="formMode === 'create'" />
        </el-form-item>
        <el-form-item label="版本" prop="version">
          <el-input v-model="form.version" placeholder="如 v1.0" />
        </el-form-item>
        <el-form-item label="大小(GB)" prop="size_gb">
          <el-input-number v-model="form.size_gb" :min="0.1" :step="0.5" />
        </el-form-item>
        <el-form-item label="描述" prop="description">
          <el-input v-model="form.description" type="textarea" rows="2" placeholder="可选" />
        </el-form-item>
        <el-form-item label="显存(GB)" prop="vram_gb">
          <el-input-number v-model="form.vram_gb" :min="0" :step="1" placeholder="可选" clearable style="width: 100%" />
        </el-form-item>
        <el-form-item label="量化类型" prop="quantization_type">
          <el-select v-model="form.quantization_type" placeholder="可选" clearable style="width: 100%">
            <el-option label="无" value="" />
            <el-option label="AWQ" value="awq" />
            <el-option label="GPTQ" value="gptq" />
          </el-select>
        </el-form-item>
        <el-form-item label="硬件类型" prop="hardware_type">
          <el-select v-model="form.hardware_type" style="width: 100%">
            <el-option label="NVIDIA" value="nvidia" />
            <el-option label="昇腾" value="ascend" />
          </el-select>
        </el-form-item>
        <el-form-item label="能力标签" prop="capability_tags">
          <el-select v-model="form.capability_tags" multiple collapse-tags placeholder="可选，用于调度" style="width: 100%">
            <el-option v-for="c in capabilityOptions" :key="c.code" :label="c.name" :value="c.code" />
          </el-select>
        </el-form-item>
        <el-form-item label="场景标签" prop="scenario_tags">
          <el-select v-model="form.scenario_tags" multiple collapse-tags placeholder="可选，用于调度" style="width: 100%">
            <el-option v-for="s in scenarioOptions" :key="s.code" :label="s.name" :value="s.code" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showForm = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitForm">确定</el-button>
      </template>
    </el-dialog>

    <!-- 详情弹窗 -->
    <el-dialog v-model="showDetail" title="基础模型详情" width="520px">
      <el-descriptions v-if="detail" :column="1" border class="detail-desc full-content" label-align="left" :label-width="100">
        <el-descriptions-item label="ID">{{ detail.id }}</el-descriptions-item>
        <el-descriptions-item label="名称">{{ detail.name }}</el-descriptions-item>
        <el-descriptions-item label="来源路径">{{ detail.source_path || '-' }}</el-descriptions-item>
        <el-descriptions-item label="版本">{{ detail.version }}</el-descriptions-item>
        <el-descriptions-item label="大小">{{ detail.size_gb }} GB</el-descriptions-item>
        <el-descriptions-item label="描述">{{ detail.description || '-' }}</el-descriptions-item>
        <el-descriptions-item label="显存(GB)">{{ detail.vram_gb != null ? detail.vram_gb : '-' }}</el-descriptions-item>
        <el-descriptions-item label="量化类型">{{ detail.quantization_type || '-' }}</el-descriptions-item>
        <el-descriptions-item label="硬件类型">{{ detail.hardware_type === 'ascend' ? '昇腾' : (detail.hardware_type || 'NVIDIA') }}</el-descriptions-item>
        <el-descriptions-item label="能力标签">{{ (detail.capability_tags && detail.capability_tags.length) ? detail.capability_tags.join(', ') : '-' }}</el-descriptions-item>
        <el-descriptions-item label="场景标签">{{ (detail.scenario_tags && detail.scenario_tags.length) ? detail.scenario_tags.join(', ') : '-' }}</el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ formatDate(detail.created_at) }}</el-descriptions-item>
        <el-descriptions-item label="创建人">{{ detail.created_by_username || '-' }}</el-descriptions-item>
      </el-descriptions>
    </el-dialog>

  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { baseModelsApi, usersApi, capabilitiesApi, scenariosApi } from '@/api'
import EmptyState from '@/components/EmptyState.vue'
import ActiveFilterHint from '@/components/ActiveFilterHint.vue'

const userStore = useUserStore()
const loading = ref(false)
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const search = ref('')
const versionFilter = ref('')
const creatorFilter = ref(null)
const creatorOptions = ref([])
const createdAtRange = ref(null)
const sortBy = ref('created_at')
const sortOrder = ref('desc')
const showMoreFilters = ref(false)
const listReady = ref(false)
let searchTimer = null
const selectedCandidateKey = ref('')

const BASE_SORT_LABELS = { created_at: '创建时间', name: '名称', version: '版本', size_gb: '大小(GB)' }

const extraFilterItems = computed(() => {
  const items = []
  if (versionFilter.value) items.push({ key: 'version', label: '版本', text: versionFilter.value })
  if (creatorFilter.value != null) {
    const user = creatorOptions.value.find((u) => u.id === creatorFilter.value)
    items.push({ key: 'creator', label: '创建人', text: user?.username || `#${creatorFilter.value}` })
  }
  if (createdAtRange.value?.length === 2) {
    items.push({ key: 'createdAt', label: '创建时间', text: `${createdAtRange.value[0]} 至 ${createdAtRange.value[1]}` })
  }
  if (sortBy.value !== 'created_at' || sortOrder.value !== 'desc') {
    items.push({
      key: 'sort',
      label: '排序',
      text: `${BASE_SORT_LABELS[sortBy.value] || sortBy.value} ${sortOrder.value === 'asc' ? '正序' : '倒序'}`
    })
  }
  return items
})

function clearExtraFilter(key) {
  if (key === 'version') versionFilter.value = ''
  else if (key === 'creator') creatorFilter.value = null
  else if (key === 'createdAt') createdAtRange.value = null
  else if (key === 'sort') {
    sortBy.value = 'created_at'
    sortOrder.value = 'desc'
  }
}

function clearExtraFilters() {
  versionFilter.value = ''
  creatorFilter.value = null
  createdAtRange.value = null
  sortBy.value = 'created_at'
  sortOrder.value = 'desc'
}

const showForm = ref(false)
const formRef = ref()
const formMode = ref('create')
const form = reactive({
  name: '', source_path: '', version: 'v1.0', size_gb: 7, description: '',
  vram_gb: null, quantization_type: '', hardware_type: 'nvidia',
  capability_tags: [], scenario_tags: [], serving_name: ''
})
const formRules = {
  name: [{ required: true, message: '请输入名称', trigger: 'blur' }]
}
const editId = ref(null)
const submitting = ref(false)

const showDetail = ref(false)
const detail = ref(null)
const deleting = ref(false)
const capabilityOptions = ref([])
const scenarioOptions = ref([])
const scanCandidates = ref([])

function formatDate(s) {
  if (!s) return '-'
  return new Date(s).toLocaleString('zh-CN')
}

function candidateKey(c) {
  return `${c.name}@@${c.source_path || ''}`
}

function onSortChange({ prop, order }) {
  if (!prop) return
  sortBy.value = prop
  sortOrder.value = order === 'ascending' ? 'asc' : 'desc'
  page.value = 1
  loadData()
}

async function loadData() {
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize.value, search: search.value, version: versionFilter.value, sort_by: sortBy.value, sort_order: sortOrder.value }
    if (creatorFilter.value != null) params.created_by = creatorFilter.value
    if (createdAtRange.value && createdAtRange.value.length === 2) {
      params.created_at_start = createdAtRange.value[0]
      params.created_at_end = createdAtRange.value[1]
    }
    const res = await baseModelsApi.list(params)
    items.value = res.items
    total.value = res.total
  } finally {
    loading.value = false
  }
}

function openCreate() {
  formMode.value = 'create'
  resetForm()
  loadScanCandidates()
  showForm.value = true
}

function openEdit(row) {
  formMode.value = 'edit'
  editId.value = row.id
  form.name = row.name
  form.source_path = row.source_path || ''
  form.version = row.version || 'v1.0'
  form.size_gb = row.size_gb || 7
  form.description = row.description || ''
  form.vram_gb = row.vram_gb != null ? row.vram_gb : null
  form.quantization_type = row.quantization_type || ''
  form.hardware_type = row.hardware_type || 'nvidia'
  form.capability_tags = Array.isArray(row.capability_tags) ? [...row.capability_tags] : []
  form.scenario_tags = Array.isArray(row.scenario_tags) ? [...row.scenario_tags] : []
  showForm.value = true
}

function resetForm() {
  editId.value = null
  form.name = ''
  form.source_path = ''
  form.version = 'v1.0'
  form.size_gb = 7
  form.description = ''
  form.vram_gb = null
  form.quantization_type = ''
  form.hardware_type = 'nvidia'
  form.capability_tags = []
  form.scenario_tags = []
  form.serving_name = ''
  selectedCandidateKey.value = ''
}

async function loadScanCandidates() {
  try {
    const res = await baseModelsApi.listScanCandidates()
    scanCandidates.value = (res.items || []).filter((item) => item.enabled !== false && item.name)
    if (!scanCandidates.value.length) {
      ElMessage.warning('未扫描到可添加的真实模型，请确认 models.nvidia.json 与 models.ascend.json 可读')
    } else {
      ElMessage.success(`已扫描到 ${scanCandidates.value.length} 个真实模型`)
    }
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '扫描失败')
  }
}

function handleCandidateChange(key) {
  const candidate = scanCandidates.value.find((item) => candidateKey(item) === key)
  if (!candidate) return
  form.name = candidate.name
  form.source_path = candidate.source_path || ''
  form.version = candidate.version || 'v1.0'
  form.size_gb = candidate.size_gb || 0
  form.description = candidate.description || ''
  form.vram_gb = candidate.vram_gb ?? null
  form.quantization_type = candidate.quantization_type || ''
  form.hardware_type = candidate.hardware_type || 'nvidia'
  form.serving_name = candidate.serving_name || ''
}

async function submitForm() {
  await formRef.value.validate()
  submitting.value = true
  try {
    if (formMode.value === 'create') {
      await baseModelsApi.create(form)
      ElMessage.success('添加成功')
    } else {
      await baseModelsApi.update(editId.value, form)
      ElMessage.success('更新成功')
    }
    showForm.value = false
    loadData()
  } finally {
    submitting.value = false
  }
}

async function openDetail(id) {
  detail.value = await baseModelsApi.get(id)
  showDetail.value = true
}

async function confirmDeleteById(id) {
  deleting.value = true
  try {
    await baseModelsApi.delete(id)
    ElMessage.success('删除成功')
    loadData()
  } finally {
    deleting.value = false
  }
}

onMounted(async () => {
  try {
    creatorOptions.value = await usersApi.listOptions() || []
  } catch { creatorOptions.value = [] }
  try {
    capabilityOptions.value = await capabilitiesApi.listOptions() || []
  } catch { capabilityOptions.value = [] }
  try {
    scenarioOptions.value = await scenariosApi.listOptions() || []
  } catch { scenarioOptions.value = [] }
  await loadData()
  listReady.value = true
})

watch(
  () => [versionFilter.value, creatorFilter.value, createdAtRange.value, sortBy.value, sortOrder.value],
  () => {
    if (!listReady.value) return
    page.value = 1
    loadData()
  }
)
watch(search, () => {
  if (!listReady.value) return
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    page.value = 1
    loadData()
  }, 300)
})
</script>

<style scoped>
.detail-desc { margin-bottom: 16px; }
.full-content :deep(.el-descriptions__content),
.full-content :deep(.el-descriptions__label) {
  word-break: break-word;
  overflow-wrap: break-word;
  white-space: normal;
}
.base-models-page :deep(.el-table th.el-table__cell) { white-space: nowrap; }
.pagination { margin-top: 16px; justify-content: flex-end; }
</style>
