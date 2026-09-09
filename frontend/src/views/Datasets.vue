<template>
  <div class="datasets-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">数据集</h2>
        <p class="page-desc">上传图文或文本监督数据，供训练与评估使用</p>
      </div>
      <el-button v-if="userStore.hasPermission('dataset:create')" type="primary" @click="showUpload = true">
        <el-icon><Upload /></el-icon>
        上传数据集
      </el-button>
    </div>
    <el-card>
      <div class="toolbar">
        <el-input
          v-model="search"
          placeholder="名称或描述"
          clearable
          style="width: 180px"
        />
        <el-button type="primary" link @click="showMoreFilters = !showMoreFilters">
          {{ showMoreFilters ? '收起筛选' : extraFilterItems.length ? `更多筛选 (${extraFilterItems.length})` : '更多筛选' }}
        </el-button>
        <el-popconfirm
          v-if="userStore.hasPermission('dataset:delete') && selectedIds.length > 0"
          :title="`确定要删除选中的 ${selectedIds.length} 个数据集吗？`"
          confirm-button-text="删除"
          cancel-button-text="取消"
          @confirm="handleBatchDelete"
        >
          <template #reference>
            <el-button type="danger" plain :loading="batchDeleting">
              批量删除 ({{ selectedIds.length }})
            </el-button>
          </template>
        </el-popconfirm>
      </div>
      <div v-show="showMoreFilters" class="toolbar toolbar-more">
        <el-input
          v-model="versionFilter"
          placeholder="版本关键词"
          clearable
          style="width: 120px"
        />
        <el-input-number
          v-model="sampleCountMin"
          placeholder="样本数≥"
          :min="0"
          controls-position="right"
          style="width: 110px"
        />
        <el-input-number
          v-model="sampleCountMax"
          placeholder="样本数≤"
          :min="0"
          controls-position="right"
          style="width: 110px"
        />
        <el-select v-model="creatorFilter" placeholder="创建人" clearable style="width: 120px">
          <el-option label="全部" :value="null" />
          <el-option v-for="u in creatorOptions" :key="u.id" :label="u.username" :value="u.id" />
        </el-select>
        <el-date-picker v-model="createdAtRange" type="daterange" range-separator="至" start-placeholder="创建时间起" end-placeholder="创建时间止" value-format="YYYY-MM-DD" clearable style="width: 240px" />
        <el-select v-model="sortBy" placeholder="排序" style="width: 130px">
          <el-option label="创建时间" value="created_at" />
          <el-option label="名称" value="name" />
          <el-option label="文件大小" value="file_size" />
          <el-option label="样本数" value="sample_count" />
          <el-option label="版本" value="version" />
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
      <el-table
        ref="tableRef"
        v-loading="loading"
        :data="items"
        stripe
        :default-sort="{ prop: sortBy, order: sortOrder === 'asc' ? 'ascending' : 'descending' }"
        @selection-change="onSelectionChange"
        @sort-change="onSortChange"
      >
        <el-table-column v-if="userStore.hasPermission('dataset:delete')" type="selection" width="50" />
        <template #empty>
          <EmptyState type="dataset" action-text="上传数据集" :show-action="userStore.hasPermission('dataset:create')" @action="showUpload = true" />
        </template>
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="name" label="名称" min-width="180" sortable="custom" />
        <el-table-column prop="file_size" label="文件大小" width="120" sortable="custom">
          <template #default="{ row }">{{ formatSize(row.file_size) }}</template>
        </el-table-column>
        <el-table-column prop="version" label="版本" width="90" />
        <el-table-column label="谱系" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">{{ row.lineage || (row.parent_id ? `#${row.parent_id}` : '根版本') }}</template>
        </el-table-column>
        <el-table-column label="质量" width="100">
          <template #default="{ row }">{{ row.quality_label || '-' }}</template>
        </el-table-column>
        <el-table-column prop="sample_count" label="样本数" width="100" sortable="custom" />
        <el-table-column prop="created_by_username" label="创建人" width="100">
          <template #default="{ row }">{{ row.created_by_username || '-' }}</template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="180" sortable="custom">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <div class="op-btns">
              <el-button link type="primary" size="small" @click="openDetail(row.id)">查看</el-button>
              <el-button v-if="userStore.hasPermission('dataset:view')" link type="success" size="small" @click="handleDownload(row)">下载</el-button>
              <el-popconfirm
                v-if="userStore.hasPermission('dataset:delete')"
                title="确定要删除该数据集吗？"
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

    <!-- 上传弹窗 -->
    <el-dialog v-model="showUpload" title="上传数据集" width="500px" @close="resetUpload">
      <el-form ref="uploadFormRef" :model="uploadForm" :rules="uploadRules" label-width="80px">
        <el-form-item label="名称" prop="name">
          <el-input v-model="uploadForm.name" placeholder="可选，默认使用文件名" />
        </el-form-item>
        <el-form-item label="描述" prop="description">
          <el-input v-model="uploadForm.description" type="textarea" rows="2" placeholder="可选" />
        </el-form-item>
        <el-form-item label="父版本">
          <el-select v-model="uploadForm.parent_id" clearable filterable placeholder="同名上传将自动挂到上一版" style="width: 100%">
            <el-option v-for="d in items" :key="d.id" :label="`${d.name} ${d.version} (#${d.id})`" :value="d.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="版本号">
          <el-input v-model="uploadForm.version" placeholder="留空则自动递增，如 v1.1" />
        </el-form-item>
        <el-form-item label="质量">
          <el-select v-model="uploadForm.quality_status" style="width: 100%">
            <el-option label="草稿" value="draft" />
            <el-option label="已复核" value="reviewed" />
            <el-option label="生产可用" value="production" />
          </el-select>
        </el-form-item>
        <el-form-item label="质量说明">
          <el-input v-model="uploadForm.quality_notes" type="textarea" rows="2" placeholder="标注来源、清洗规则或抽检结论" />
        </el-form-item>
        <el-form-item label="文件" required>
          <el-upload
            ref="uploadRef"
            :auto-upload="false"
            :limit="1"
            :on-change="onFileChange"
            accept=".jsonl,.json,.csv,.txt,.zip"
          >
            <el-button type="primary">选择文件</el-button>
          </el-upload>
          <div>图文训练：ZIP 内包含 train.json 和 images/，最大 512 MiB。纯文本训练：JSON/JSONL 的 conversations、prompt/response 或 instruction/output；CSV 使用对应列；TXT 使用 JSONL 问答记录（最大 20 MiB）。</div>
        </el-form-item>
        <div v-if="uploading" class="upload-progress">
          <el-progress :percentage="uploadProgress" :status="uploadProgress === 100 ? 'success' : undefined" />
        </div>
      </el-form>
      <template #footer>
        <el-button :disabled="uploading" @click="showUpload = false">取消</el-button>
        <el-button type="primary" :loading="uploading" :disabled="!uploadFile" @click="submitUpload">上传</el-button>
      </template>
    </el-dialog>

    <!-- 详情弹窗 -->
    <el-dialog v-model="showDetail" title="数据集详情" width="680px">
      <el-descriptions v-if="detail" :column="1" border class="detail-desc full-content" label-align="left" :label-width="100">
        <el-descriptions-item label="ID">{{ detail.id }}</el-descriptions-item>
        <el-descriptions-item label="名称">{{ detail.name }}</el-descriptions-item>
        <el-descriptions-item label="描述">{{ detail.description || '-' }}</el-descriptions-item>
        <el-descriptions-item label="文件大小">{{ formatSize(detail.file_size) }}</el-descriptions-item>
        <el-descriptions-item label="版本">{{ detail.version }}</el-descriptions-item>
        <el-descriptions-item label="谱系">{{ detail.lineage || '根版本' }}</el-descriptions-item>
        <el-descriptions-item label="质量">{{ detail.quality_label || '-' }}</el-descriptions-item>
        <el-descriptions-item v-if="detail.quality_notes" label="质量说明">{{ detail.quality_notes }}</el-descriptions-item>
        <el-descriptions-item label="样本数">{{ detail.sample_count }}</el-descriptions-item>
        <el-descriptions-item label="创建人">{{ detail.created_by_username || '-' }}</el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ formatDate(detail.created_at) }}</el-descriptions-item>
      </el-descriptions>
      <div v-if="detail" class="preview-section">
        <h4>样本预览（前 {{ previewSamples.length }} 条）</h4>
        <div v-if="previewLoading" class="preview-loading">
          <el-icon class="is-loading"><Loading /></el-icon>
          <span>加载中...</span>
        </div>
        <div v-else-if="previewSamples.length > 0" class="preview-table-wrap">
          <el-table :data="previewSamples" size="small" max-height="200" border>
            <el-table-column
              v-for="key in previewColumns"
              :key="String(key)"
              :prop="key"
              :label="key"
              min-width="120"
              show-overflow-tooltip
            >
              <template #default="{ row }">
                {{ formatPreviewCell(row[key]) }}
              </template>
            </el-table-column>
          </el-table>
        </div>
        <el-empty v-else description="暂无样本数据" :image-size="60" />
      </div>
      <div v-if="detail?.lineage_graph" class="preview-section">
        <h4>谱系</h4>
        <p class="lineage-line">上游：{{ (detail.lineage_graph.ancestors || []).map((a) => `${a.name} ${a.version}`).join(' → ') || '无' }}</p>
        <p class="lineage-line">当前：{{ detail.lineage_graph.current?.name }} {{ detail.lineage_graph.current?.version }}</p>
        <p class="lineage-line">下游：{{ (detail.lineage_graph.children || []).map((a) => `${a.name} ${a.version}`).join('、') || '无' }}</p>
        <p class="lineage-line">被任务使用：{{ (detail.lineage_graph.used_by_tasks || []).map((t) => t.name || `#${t.id}`).join('、') || '无' }}</p>
      </div>
    </el-dialog>

  </div>
</template>

<script setup>
import { ref, reactive, computed, watch, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { Loading, Upload } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { datasetsApi, usersApi } from '@/api'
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
const sampleCountMin = ref(null)
const sampleCountMax = ref(null)
const creatorFilter = ref(null)
const creatorOptions = ref([])
const createdAtRange = ref(null)
const sortBy = ref('created_at')
const sortOrder = ref('desc')
const showMoreFilters = ref(false)
const listReady = ref(false)
let searchTimer = null

const DATASET_SORT_LABELS = {
  created_at: '创建时间',
  name: '名称',
  file_size: '文件大小',
  sample_count: '样本数',
  version: '版本'
}

const extraFilterItems = computed(() => {
  const items = []
  if (versionFilter.value) items.push({ key: 'version', label: '版本', text: versionFilter.value })
  if (sampleCountMin.value != null) items.push({ key: 'sampleMin', label: '样本数≥', text: String(sampleCountMin.value) })
  if (sampleCountMax.value != null) items.push({ key: 'sampleMax', label: '样本数≤', text: String(sampleCountMax.value) })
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
      text: `${DATASET_SORT_LABELS[sortBy.value] || sortBy.value} ${sortOrder.value === 'asc' ? '正序' : '倒序'}`
    })
  }
  return items
})

function clearExtraFilter(key) {
  if (key === 'version') versionFilter.value = ''
  else if (key === 'sampleMin') sampleCountMin.value = null
  else if (key === 'sampleMax') sampleCountMax.value = null
  else if (key === 'creator') creatorFilter.value = null
  else if (key === 'createdAt') createdAtRange.value = null
  else if (key === 'sort') {
    sortBy.value = 'created_at'
    sortOrder.value = 'desc'
  }
}

function clearExtraFilters() {
  versionFilter.value = ''
  sampleCountMin.value = null
  sampleCountMax.value = null
  creatorFilter.value = null
  createdAtRange.value = null
  sortBy.value = 'created_at'
  sortOrder.value = 'desc'
}

const showUpload = ref(false)
const uploadRef = ref()
const uploadFormRef = ref()
const uploadForm = reactive({ name: '', description: '', parent_id: null, version: '', quality_status: 'draft', quality_notes: '' })
const uploadRules = {}
const uploadFile = ref(null)
const uploading = ref(false)

const showDetail = ref(false)
const detail = ref(null)
const previewSamples = ref([])
const previewLoading = ref(false)

const previewColumns = computed(() => {
  const keys = new Set()
  previewSamples.value.forEach((s) => Object.keys(s || {}).forEach((k) => keys.add(k)))
  return Array.from(keys)
})

function formatPreviewCell(val) {
  if (val == null) return '-'
  if (typeof val === 'object') return JSON.stringify(val).slice(0, 100)
  return String(val)
}
const deleting = ref(false)
const tableRef = ref()
const selectedIds = ref([])
const batchDeleting = ref(false)
const uploadProgress = ref(0)

function formatSize(bytes) {
  if (!bytes) return '0 B'
  const k = 1024
  const units = ['B', 'KB', 'MB', 'GB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return (bytes / Math.pow(k, i)).toFixed(2) + ' ' + units[i]
}

function formatDate(s) {
  if (!s) return '-'
  return new Date(s).toLocaleString('zh-CN')
}

function onFileChange(file) {
  uploadFile.value = file.raw
  uploadProgress.value = 0
}

function onSelectionChange(selection) {
  selectedIds.value = selection.map((r) => r.id)
}

function handleQuery() {
  page.value = 1
  loadData()
}

function onSortChange({ prop, order }) {
  if (!prop) return
  sortBy.value = prop
  sortOrder.value = order === 'ascending' ? 'asc' : 'desc'
  page.value = 1
  loadData()
}

function resetUpload() {
  uploadForm.name = ''
  uploadForm.description = ''
  uploadForm.parent_id = null
  uploadForm.version = ''
  uploadForm.quality_status = 'draft'
  uploadForm.quality_notes = ''
  uploadFile.value = null
  uploadProgress.value = 0
  uploadRef.value?.clearFiles()
}

async function loadData() {
  loading.value = true
  try {
    const params = {
      page: page.value,
      page_size: pageSize.value,
      search: search.value || undefined,
      sort_by: sortBy.value,
      sort_order: sortOrder.value
    }
    if (versionFilter.value) params.version = versionFilter.value
    if (sampleCountMin.value != null) params.sample_count_min = sampleCountMin.value
    if (sampleCountMax.value != null) params.sample_count_max = sampleCountMax.value
    if (creatorFilter.value != null) params.created_by = creatorFilter.value
    if (createdAtRange.value && createdAtRange.value.length === 2) {
      params.created_at_start = createdAtRange.value[0]
      params.created_at_end = createdAtRange.value[1]
    }
    const res = await datasetsApi.list(params)
    items.value = res.items
    total.value = res.total
  } finally {
    loading.value = false
  }
}

async function submitUpload() {
  if (!uploadFile.value) {
    ElMessage.warning('请选择文件')
    return
  }
  uploading.value = true
  uploadProgress.value = 0
  try {
    await datasetsApi.upload(
      uploadFile.value,
      uploadForm.name,
      uploadForm.description,
      (e) => {
        if (e.total) {
          uploadProgress.value = Math.round((e.loaded / e.total) * 100)
        }
      },
      {
        parent_id: uploadForm.parent_id,
        version: uploadForm.version,
        quality_status: uploadForm.quality_status,
        quality_notes: uploadForm.quality_notes
      }
    )
    ElMessage.success('上传成功')
    showUpload.value = false
    resetUpload()
    loadData()
  } finally {
    uploading.value = false
    uploadProgress.value = 0
  }
}

async function openDetail(id) {
  detail.value = await datasetsApi.get(id)
  showDetail.value = true
  previewSamples.value = []
  previewLoading.value = true
  try {
    const res = await datasetsApi.preview(id, 5)
    previewSamples.value = res.samples || []
  } catch {
    previewSamples.value = []
  } finally {
    previewLoading.value = false
  }
}

async function handleDownload(row) {
  try {
    const blob = await datasetsApi.download(row.id)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = (row.name || 'dataset') + (row.name?.match(/\.[^.]+$/) ? '' : '.jsonl')
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success('下载已开始')
  } catch (e) {
    ElMessage.error('下载失败')
  }
}

async function confirmDeleteById(id) {
  deleting.value = true
  try {
    await datasetsApi.delete(id)
    ElMessage.success('删除成功')
    loadData()
  } finally {
    deleting.value = false
  }
}

async function handleBatchDelete() {
  if (selectedIds.value.length === 0) return
  batchDeleting.value = true
  try {
    const res = await datasetsApi.batchDelete(selectedIds.value)
    ElMessage.success(res.message || '删除成功')
    tableRef.value?.clearSelection()
    selectedIds.value = []
    loadData()
  } finally {
    batchDeleting.value = false
  }
}

onMounted(async () => {
  try {
    creatorOptions.value = await usersApi.listOptions() || []
  } catch {
    creatorOptions.value = []
  }
  await loadData()
  listReady.value = true
})

watch(
  () => [versionFilter.value, sampleCountMin.value, sampleCountMax.value, creatorFilter.value, createdAtRange.value, sortBy.value, sortOrder.value],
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
.toolbar {
  margin-bottom: 12px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.toolbar-more {
  margin-bottom: 16px;
}
.upload-progress {
  margin-top: 12px;
  padding: 8px 0;
}
.preview-section {
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid var(--el-border-color-lighter);
}
.preview-section h4 {
  margin: 0 0 12px 0;
  font-size: 14px;
  color: var(--el-text-color-regular);
}
.lineage-line {
  margin: 0 0 6px;
  font-size: 13px;
  color: var(--el-text-color-regular);
}
.preview-loading {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.preview-table-wrap {
  overflow-x: auto;
}
.pagination { margin-top: 16px; justify-content: flex-end; }
</style>
