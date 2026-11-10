<template>
  <div class="compute-nodes-page">
    <div class="page-header">
      <p class="page-desc">注册 GPU/昇腾节点，用于任务调度与资源分配；这里优先展示真实服务器节点与真实设备状态</p>
      <el-button v-if="userStore.hasPermission('compute_node:edit')" @click="syncRealNodes">同步真实节点</el-button>
      <el-button v-if="userStore.hasPermission('compute_node:create')" type="primary" @click="openCreate">
        <el-icon><Plus /></el-icon>
        添加节点
      </el-button>
    </div>
    <el-card>
      <div class="toolbar">
        <el-input v-model="search" placeholder="搜索节点名 / 主机" clearable style="width: 220px" />
        <el-button type="primary" link @click="showMoreFilters = !showMoreFilters">
          {{ showMoreFilters ? '收起筛选' : extraFilterItems.length ? `更多筛选 (${extraFilterItems.length})` : '更多筛选' }}
        </el-button>
      </div>
      <div v-show="showMoreFilters" class="toolbar toolbar-more">
        <el-select v-model="filterStatus" placeholder="状态" clearable style="width: 110px">
          <el-option label="在线" value="online" />
          <el-option label="离线" value="offline" />
          <el-option label="维护" value="maintenance" />
        </el-select>
        <el-select v-model="filterVendor" placeholder="厂商" clearable style="width: 110px">
          <el-option label="NVIDIA" value="nvidia" />
          <el-option label="昇腾" value="ascend" />
        </el-select>
      </div>
      <ActiveFilterHint
        :visible="!showMoreFilters"
        :items="extraFilterItems"
        @remove="clearExtraFilter"
        @clear="clearExtraFilters"
      />
      <el-table v-loading="loading" :data="items" stripe>
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="name" label="名称" width="140" />
        <el-table-column prop="host" label="主机" width="140" show-overflow-tooltip />
        <el-table-column prop="vendor" label="厂商" width="90">
          <template #default="{ row }">
            <el-tag size="small">{{ row.vendor === 'ascend' ? '昇腾' : 'NVIDIA' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="device_count" label="卡数" width="80" />
        <el-table-column label="GPU 占用" min-width="200">
          <template #default="{ row }">
            <div class="gpu-summary">
              <span class="gpu-summary-text">{{ row.gpu_used || 0 }} / {{ row.device_count || 0 }}</span>
              <el-progress
                :percentage="row.device_count ? Math.round(((row.gpu_used || 0) / row.device_count) * 100) : 0"
                :stroke-width="6"
                :show-text="false"
                class="gpu-summary-bar"
              />
            </div>
            <div v-if="row.gpu_used_indexes && row.gpu_used_indexes.length" class="gpu-summary-tags">
              <el-tag v-for="i in row.gpu_used_indexes" :key="i" size="small" type="warning" class="gpu-tag">GPU{{ i }}</el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="当前任务" width="220">
          <template #default="{ row }">
            <div v-if="row.active_tasks && row.active_tasks.length" class="usage-list">
              <div v-for="t in row.active_tasks" :key="t.id" class="usage-item">
                <router-link :to="{ path: '/tasks', query: { detail: t.id } }" class="usage-link">{{ t.name || `任务 #${t.id}` }}</router-link>
                <el-tag size="small" :type="t.status === 'running' ? 'warning' : 'info'" class="usage-status">{{ taskStatusLabel(t.status) }}</el-tag>
                <span v-if="t.gpu_indexes && t.gpu_indexes.length" class="usage-gpu">[{{ t.gpu_indexes.map((i) => `GPU${i}`).join(',') }}]</span>
              </div>
            </div>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column label="绑定模型" width="220">
          <template #default="{ row }">
            <div v-if="row.deployed_models && row.deployed_models.length" class="usage-list">
              <div v-for="m in row.deployed_models" :key="m.id" class="usage-item">
                <router-link :to="{ path: '/models', query: { detail: m.id } }" class="usage-link">{{ m.name }} {{ m.version }}</router-link>
                <span v-if="m.gpu_indexes && m.gpu_indexes.length" class="usage-gpu">[{{ m.gpu_indexes.map((i) => `GPU${i}`).join(',') }}]</span>
              </div>
            </div>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === 'online' ? 'success' : row.status === 'maintenance' ? 'warning' : 'info'" size="small">
              {{ row.status === 'online' ? '在线' : row.status === 'maintenance' ? '维护' : '离线' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="labels" label="标签" min-width="120">
          <template #default="{ row }">
            <el-tag v-for="l in (row.labels || [])" :key="l" size="small" style="margin-right: 4px">{{ l }}</el-tag>
            <span v-if="!(row.labels && row.labels.length)">-</span>
          </template>
        </el-table-column>
        <el-table-column prop="last_heartbeat_at" label="最近心跳" width="165">
          <template #default="{ row }">{{ row.last_heartbeat_at ? formatTime(row.last_heartbeat_at) : '-' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="260" fixed="right">
          <template #default="{ row }">
            <div class="op-btns">
              <el-button link type="primary" size="small" @click="openStats(row)">设备状态</el-button>
              <el-button link type="primary" size="small" @click="openDetail(row)">查看</el-button>
              <el-button v-if="userStore.hasPermission('compute_node:edit')" link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
              <el-popconfirm
                v-if="userStore.hasPermission('compute_node:delete')"
                title="确定删除该节点吗？"
                @confirm="confirmDelete(row.id)"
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
        :page-sizes="[10, 20, 50]"
        layout="total, sizes, prev, pager, next"
        class="pagination"
        @current-change="loadData"
        @size-change="loadData"
      />
    </el-card>

    <el-dialog v-model="showForm" :title="formMode === 'create' ? '添加节点' : '编辑节点'" width="500px" @close="resetForm">
      <el-form ref="formRef" :model="form" :rules="formRules" label-width="100px">
        <el-form-item label="名称" prop="name">
          <el-input v-model="form.name" placeholder="如 本地节点" />
        </el-form-item>
        <el-form-item label="主机" prop="host">
          <el-input v-model="form.host" placeholder="空或本机 hostname 表示本机" />
        </el-form-item>
        <el-form-item label="厂商" prop="vendor">
          <el-select v-model="form.vendor" style="width: 100%">
            <el-option label="NVIDIA" value="nvidia" />
            <el-option label="昇腾" value="ascend" />
          </el-select>
        </el-form-item>
        <el-form-item label="卡数" prop="device_count">
          <el-input-number v-model="form.device_count" :min="1" :max="64" />
        </el-form-item>
        <el-form-item label="标签" prop="labels">
          <el-select v-model="form.labels" multiple filterable allow-create placeholder="如 A100, train" style="width: 100%" />
        </el-form-item>
        <el-form-item label="状态" prop="status">
          <el-select v-model="form.status" style="width: 100%">
            <el-option label="在线" value="online" />
            <el-option label="离线" value="offline" />
            <el-option label="维护" value="maintenance" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showForm = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitForm">确定</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="showDetail" title="节点详情" width="640px">
      <template v-if="detail">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="ID">{{ detail.id }}</el-descriptions-item>
          <el-descriptions-item label="名称">{{ detail.name }}</el-descriptions-item>
          <el-descriptions-item label="主机">{{ detail.host || '-' }}</el-descriptions-item>
          <el-descriptions-item label="厂商">{{ detail.vendor === 'ascend' ? '昇腾' : 'NVIDIA' }}</el-descriptions-item>
          <el-descriptions-item label="卡数">{{ detail.device_count }}</el-descriptions-item>
          <el-descriptions-item label="GPU 占用">
            <div class="gpu-summary">
              <span class="gpu-summary-text">{{ detail.gpu_used || 0 }} / {{ detail.device_count || 0 }}</span>
              <el-progress
                :percentage="detail.device_count ? Math.round(((detail.gpu_used || 0) / detail.device_count) * 100) : 0"
                :stroke-width="8"
                :show-text="false"
                class="gpu-summary-bar"
              />
            </div>
          </el-descriptions-item>
          <el-descriptions-item label="标签">{{ (detail.labels || []).join(', ') || '-' }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ detail.status === 'online' ? '在线' : detail.status === 'maintenance' ? '维护' : '离线' }}</el-descriptions-item>
          <el-descriptions-item label="最近心跳">{{ detail.last_heartbeat_at ? formatTime(detail.last_heartbeat_at) : '-' }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ formatTime(detail.created_at) }}</el-descriptions-item>
        </el-descriptions>
        <div v-if="detail.gpus && detail.gpus.length" class="detail-section">
          <h4>每张 GPU 占用</h4>
          <el-table :data="detail.gpus" size="small" border stripe>
            <el-table-column label="GPU" width="80">
              <template #default="{ row }">GPU{{ row.index }}</template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="row.in_use ? 'warning' : 'success'" size="small">{{ row.in_use ? '占用中' : '空闲' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="占用任务/模型">
              <template #default="{ row }">
                <div v-if="row.assignments && row.assignments.length" class="usage-list">
                  <div v-for="a in row.assignments" :key="`${a.type}-${a.id}`" class="usage-item">
                    <el-tag size="small" :type="a.type === 'task' ? 'warning' : a.type === 'process' ? 'danger' : 'success'" class="usage-status">{{ a.type === 'task' ? '任务' : a.type === 'process' ? '进程' : '模型' }}</el-tag>
                    <router-link
                      v-if="a.type === 'task'"
                      :to="{ path: '/tasks', query: { detail: a.id } }"
                      class="usage-link"
                    >{{ a.name || `#${a.id}` }}</router-link>
                    <router-link
                      v-else-if="a.type === 'model'"
                      :to="{ path: '/models', query: { detail: a.id } }"
                      class="usage-link"
                    >{{ a.name || `#${a.id}` }}</router-link>
                    <span v-else class="usage-link">{{ a.name || '硬件占用' }}</span>
                    <span v-if="a.eta_label" class="usage-gpu">{{ a.eta_label }}</span>
                  </div>
                </div>
                <span v-else>-</span>
              </template>
            </el-table-column>
          </el-table>
        </div>
        <div class="detail-section">
          <h4>当前占用任务</h4>
          <div v-if="detail.active_tasks && detail.active_tasks.length" class="usage-list block">
            <div v-for="t in detail.active_tasks" :key="t.id" class="usage-item">
              <router-link :to="{ path: '/tasks', query: { detail: t.id } }" class="usage-link">{{ t.name || `任务 #${t.id}` }}</router-link>
              <el-tag size="small" :type="t.status === 'running' ? 'warning' : 'info'" class="usage-status">{{ t.status }}</el-tag>
              <span class="usage-gpu">GPU 数 {{ t.gpu_count }}</span>
              <span v-if="t.gpu_indexes && t.gpu_indexes.length" class="usage-gpu">[{{ t.gpu_indexes.map((i) => `GPU${i}`).join(',') }}]</span>
              <span v-if="t.eta_label" class="usage-gpu">{{ t.eta_label }}</span>
            </div>
          </div>
          <span v-else class="empty-hint">暂无运行中任务</span>
        </div>
        <div class="detail-section">
          <h4>绑定模型</h4>
          <div v-if="detail.deployed_models && detail.deployed_models.length" class="usage-list block">
            <div v-for="m in detail.deployed_models" :key="m.id" class="usage-item">
              <router-link :to="{ path: '/models', query: { detail: m.id } }" class="usage-link">{{ m.name }} {{ m.version }}</router-link>
              <span v-if="m.gpu_indexes && m.gpu_indexes.length" class="usage-gpu">[{{ m.gpu_indexes.map((i) => `GPU${i}`).join(',') }}]</span>
              <span v-if="m.endpoint" class="usage-endpoint">{{ m.endpoint }}</span>
              <span v-if="m.eta_label" class="usage-gpu">{{ m.eta_label }}</span>
            </div>
          </div>
          <span v-else class="empty-hint">暂无绑定模型</span>
        </div>
      </template>
    </el-dialog>

    <el-dialog v-model="showStats" title="设备状态" width="560px">
      <div v-if="statsLoading" class="stats-loading"><el-icon class="is-loading" :size="24"><Loading /></el-icon> 加载中...</div>
      <div v-else-if="nodeStats">
        <div v-for="g in (nodeStats.gpus || [])" :key="g.index" class="gpu-row">
          <div class="gpu-heading">
            <span class="gpu-name">{{ g.vendor === 'ascend' ? 'NPU' : 'GPU' }} {{ g.index }}<span v-if="g.name"> · {{ g.name }}</span></span>
          </div>
          <div class="gpu-metric-heading"><span>计算使用率</span><strong>{{ gpuUtilization(g) }}%</strong></div>
          <el-progress :percentage="gpuUtilization(g)" :stroke-width="12" :show-text="false" />
          <template v-if="g.memory_total_mb != null">
            <div class="gpu-metric-heading"><span>整卡显存占用</span><strong>{{ gpuMemoryPercent(g) }}%</strong></div>
            <el-progress :percentage="gpuMemoryPercent(g)" :stroke-width="10" :show-text="false" color="#409eff" />
            <span class="gpu-mem">{{ formatGpuMemory(g) }}</span>
            <span v-if="formatGpuProcessList(g)" class="gpu-mem">{{ formatGpuProcessList(g) }}</span>
            <span v-if="modelWeightLabel(g)" class="gpu-mem">{{ modelWeightLabel(g) }}</span>
            <span v-if="reservedMemoryHint(g)" class="gpu-mem">{{ reservedMemoryHint(g) }}</span>
          </template>
        </div>
        <p v-if="!(nodeStats.gpus && nodeStats.gpus.length)" class="empty-hint">{{ nodeStats.error || '暂无设备数据' }}</p>
      </div>
      <template #footer>
        <el-button @click="showStats = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Plus, Loading } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { computeNodesApi } from '@/api'
import { taskStatusLabel } from '@/utils/status'
import ActiveFilterHint from '@/components/ActiveFilterHint.vue'
import { gpuMemoryPercent as calcGpuMemoryPercent, formatGpuMemory, formatGpuProcess, modelWeightLabel, reservedMemoryHint } from '@/utils/gpu'

const userStore = useUserStore()
const loading = ref(false)
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const search = ref('')
const filterStatus = ref('')
const filterVendor = ref('')
const showMoreFilters = ref(false)
const listReady = ref(false)
let searchTimer = null

const extraFilterItems = computed(() => {
  const items = []
  if (filterStatus.value) {
    const labels = { online: '在线', offline: '离线', maintenance: '维护' }
    items.push({ key: 'status', label: '状态', text: labels[filterStatus.value] || filterStatus.value })
  }
  if (filterVendor.value) {
    items.push({ key: 'vendor', label: '厂商', text: filterVendor.value === 'ascend' ? '昇腾' : 'NVIDIA' })
  }
  return items
})

function clearExtraFilter(key) {
  if (key === 'status') filterStatus.value = ''
  else if (key === 'vendor') filterVendor.value = ''
}

function clearExtraFilters() {
  filterStatus.value = ''
  filterVendor.value = ''
}

const showForm = ref(false)
const formRef = ref()
const formMode = ref('create')
const form = reactive({
  name: '',
  host: '',
  vendor: 'nvidia',
  device_count: 4,
  labels: [],
  status: 'online'
})
const formRules = {
  name: [{ required: true, message: '请输入节点名称', trigger: 'blur' }]
}
const editId = ref(null)
const submitting = ref(false)

const showDetail = ref(false)
const detail = ref(null)

const showStats = ref(false)
const nodeStats = ref(null)
const statsLoading = ref(false)

function formatTime(s) {
  if (!s) return '-'
  const d = new Date(s)
  return d.toLocaleString()
}

function gpuUtilization(gpu) {
  const value = Number(gpu?.utilization_percent)
  return Number.isFinite(value) ? Math.max(0, Math.min(100, Math.round(value))) : 0
}

function gpuMemoryPercent(gpu) {
  return calcGpuMemoryPercent(gpu)
}

function formatGpuProcessList(gpu) {
  const procs = Array.isArray(gpu?.processes) ? gpu.processes : []
  if (!procs.length) return ''
  return procs.map((p) => formatGpuProcess(p)).join(' · ')
}

async function loadData() {
  loading.value = true
  try {
    const res = await computeNodesApi.list({
      page: page.value,
      page_size: pageSize.value,
      status: filterStatus.value,
      vendor: filterVendor.value,
      search: search.value
    })
    items.value = res.items || []
    total.value = res.total || 0
  } finally {
    loading.value = false
  }
}

async function syncRealNodes() {
  loading.value = true
  try {
    const res = await computeNodesApi.syncReal()
    ElMessage.success(`节点同步完成，检测到 ${res.device_count || 0} 张加速卡`)
    await loadData()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '同步失败')
  } finally {
    loading.value = false
  }
}

function openCreate() {
  formMode.value = 'create'
  resetForm()
  showForm.value = true
}

function openEdit(row) {
  formMode.value = 'edit'
  editId.value = row.id
  form.name = row.name
  form.host = row.host || ''
  form.vendor = row.vendor || 'nvidia'
  form.device_count = row.device_count ?? 1
  form.labels = Array.isArray(row.labels) ? [...row.labels] : []
  form.status = row.status || 'online'
  showForm.value = true
}

function resetForm() {
  editId.value = null
  form.name = ''
  form.host = ''
  form.vendor = 'nvidia'
  form.device_count = 4
  form.labels = []
  form.status = 'online'
}

async function submitForm() {
  await formRef.value?.validate().catch(() => {})
  submitting.value = true
  try {
    if (formMode.value === 'create') {
      await computeNodesApi.create(form)
      ElMessage.success('添加成功')
    } else {
      await computeNodesApi.update(editId.value, form)
      ElMessage.success('更新成功')
    }
    showForm.value = false
    loadData()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '操作失败')
  } finally {
    submitting.value = false
  }
}

async function openDetail(row) {
  try {
    detail.value = await computeNodesApi.get(row.id)
    showDetail.value = true
  } catch (e) {
    ElMessage.error('加载详情失败')
  }
}

async function openStats(row) {
  showStats.value = true
  nodeStats.value = null
  statsLoading.value = true
  try {
    nodeStats.value = await computeNodesApi.getStats(row.id)
  } catch (e) {
    ElMessage.error('加载设备状态失败')
  } finally {
    statsLoading.value = false
  }
}

async function confirmDelete(id) {
  try {
    await computeNodesApi.delete(id)
    ElMessage.success('删除成功')
    loadData()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || '删除失败')
  }
}

onMounted(async () => {
  await loadData()
  listReady.value = true
})

watch(
  () => [filterStatus.value, filterVendor.value],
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
.compute-nodes-page {
  padding: 0;
}
.page-header {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}
.page-title {
  margin: 0;
  font-size: 20px;
}
.page-desc {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
  flex: 1;
  min-width: 200px;
}
.pagination {
  margin-top: 16px;
  justify-content: flex-end;
}
.gpu-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 20px;
}
.gpu-heading { margin-bottom: 2px; }
.gpu-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.gpu-metric-heading {
  display: flex;
  justify-content: space-between;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  margin-top: 2px;
}
.gpu-metric-heading strong {
  color: var(--el-text-color-primary);
  font-weight: 600;
}
.gpu-mem {
  font-size: 12px;
  color: var(--text-secondary);
}
.mock-hint {
  font-size: 12px;
  color: var(--el-color-warning);
  margin-bottom: 12px;
}
.stats-loading, .empty-hint {
  color: var(--text-secondary);
  padding: 16px 0;
}
.gpu-summary {
  display: flex;
  align-items: center;
  gap: 8px;
}
.gpu-summary-text {
  font-size: 12px;
  color: var(--el-text-color-regular);
  min-width: 50px;
}
.gpu-summary-bar {
  flex: 1;
}
.gpu-summary-tags {
  margin-top: 4px;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.gpu-tag { font-size: 11px; }
.usage-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.usage-list.block { gap: 6px; }
.usage-item {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  font-size: 12px;
}
.usage-link {
  color: var(--el-color-primary);
  text-decoration: none;
}
.usage-link:hover { text-decoration: underline; }
.usage-status { flex-shrink: 0; }
.usage-gpu {
  font-size: 11px;
  color: var(--el-text-color-secondary);
}
.usage-endpoint {
  font-family: monospace;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  word-break: break-all;
}
.detail-section {
  margin-top: 16px;
}
.detail-section h4 {
  margin: 0 0 8px;
  font-size: 13px;
  color: var(--text-secondary);
}
</style>
