<template>
  <div class="dashboard">
    <div class="page-header">
      <div>
        <h2 class="page-title">工作台</h2>
        <p class="page-desc">关注运行中的任务、GPU 占用和待部署模型</p>
      </div>
      <div class="header-actions">
        <span v-if="lastUpdatedText" class="updated-at">更新于 {{ lastUpdatedText }}</span>
        <el-button :loading="refreshing" @click="refresh">
          <el-icon><Refresh /></el-icon>
          刷新
        </el-button>
      </div>
    </div>

    <el-row :gutter="16" class="stats-row">
      <el-col :xs="24" :sm="12" :md="8" :lg="4">
        <el-card shadow="hover" class="stat-card is-clickable" @click="goTasks({ status: 'active' })">
          <div class="stat-content">
            <el-icon :size="32" color="var(--color-warning)"><Loading /></el-icon>
            <div>
              <div class="stat-value">{{ stats.running_tasks }}</div>
              <div class="stat-label">进行中任务</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="8" :lg="4">
        <el-card shadow="hover" class="stat-card is-clickable" @click="goTasks({ status: 'failed' })">
          <div class="stat-content">
            <el-icon :size="32" color="var(--color-danger)"><CircleClose /></el-icon>
            <div>
              <div class="stat-value">{{ stats.failed_tasks }}</div>
              <div class="stat-label">失败待处理</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="8" :lg="4">
        <el-card shadow="hover" class="stat-card is-clickable" @click="goModels({ deployed: 'false' })">
          <div class="stat-content">
            <el-icon :size="32" color="var(--color-primary)"><Box /></el-icon>
            <div>
              <div class="stat-value">{{ stats.undeployed_models }}</div>
              <div class="stat-label">待部署模型</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="8" :lg="4">
        <el-card shadow="hover" class="stat-card is-clickable" @click="goModels({ deployed: 'true' })">
          <div class="stat-content">
            <el-icon :size="32" color="var(--color-success)"><Promotion /></el-icon>
            <div>
              <div class="stat-value">{{ stats.deployed_models }}</div>
              <div class="stat-label">已部署</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="8" :lg="4">
        <el-card shadow="hover" class="stat-card is-clickable" @click="router.push('/datasets')">
          <div class="stat-content">
            <el-icon :size="32" color="var(--color-info)"><FolderOpened /></el-icon>
            <div>
              <div class="stat-value">{{ stats.total_datasets }}</div>
              <div class="stat-label">数据集</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="8" :lg="4">
        <el-card shadow="hover" class="stat-card is-clickable" @click="router.push('/compute-nodes')">
          <div class="stat-content">
            <el-icon :size="32" color="var(--color-primary)"><Cpu /></el-icon>
            <div>
              <div class="stat-value">{{ workbench.gpu_used }}/{{ workbench.gpu_total }}</div>
              <div class="stat-label">GPU 占用</div>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-card class="matrix-card" shadow="hover">
      <template #header>
        <div class="card-head">
          <span>GPU 占用矩阵</span>
          <span class="card-head-hint">训练任务与已部署模型按卡展示，空闲格可点进算力节点</span>
        </div>
      </template>
      <div v-if="workbench.gpu_matrix?.length" class="gpu-matrix">
        <div v-for="node in workbench.gpu_matrix" :key="node.id" class="matrix-node">
          <div class="matrix-node-head">
            <router-link class="matrix-node-name" :to="'/compute-nodes'">{{ node.name }}</router-link>
            <el-tag size="small" :type="node.status === 'online' ? 'success' : 'info'">
              {{ node.status === 'online' ? '在线' : node.status === 'maintenance' ? '维护' : '离线' }}
            </el-tag>
            <span class="matrix-used">{{ node.gpu_used }}/{{ node.device_count }}</span>
          </div>
          <div class="matrix-gpus">
            <div
              v-for="g in node.gpus"
              :key="`${node.id}-${g.index}`"
              class="gpu-cell"
              :class="g.busy ? 'is-busy' : 'is-free'"
            >
              <div class="gpu-cell-idx">
                GPU {{ g.index }}
                <span v-if="formatGpuMemory(g)" class="gpu-cell-mem">{{ formatGpuMemory(g) }}</span>
              </div>
              <div v-if="g.memory_total_mb != null" class="gpu-cell-bar">
                <el-progress
                  :percentage="calcGpuMemoryPercent(g)"
                  color="#409eff"
                  :stroke-width="8"
                  :show-text="false"
                />
              </div>
              <div v-if="g.occupants.length" class="gpu-cell-body">
                <div v-for="(o, oi) in g.occupants" :key="oi" class="gpu-occupant">
                  <el-tag size="small" :type="o.kind === 'task' ? 'warning' : o.kind === 'process' ? 'danger' : 'success'">
                    {{ o.kind === 'task' ? '训练' : o.kind === 'process' ? '进程' : '部署' }}
                  </el-tag>
                  <router-link
                    v-if="o.kind === 'task'"
                    :to="{ path: '/tasks', query: { detail: o.id } }"
                    class="gpu-link"
                  >{{ o.name || `#${o.id}` }}</router-link>
                  <router-link
                    v-else-if="o.kind === 'model'"
                    :to="{ path: '/models', query: { detail: o.id } }"
                    class="gpu-link"
                  >{{ o.name || `#${o.id}` }}</router-link>
                  <span v-else class="gpu-link">{{ o.name || '硬件占用' }}</span>
                  <div v-if="o.eta_label" class="gpu-eta">{{ o.eta_label }}</div>
                  <div v-if="o.kind === 'model' && o.size_gb" class="gpu-eta">权重 {{ Number(o.size_gb).toFixed(2) }} GB</div>
                </div>
              </div>
              <div v-else class="gpu-cell-empty">空闲</div>
            </div>
          </div>
        </div>
      </div>
      <el-empty v-else description="暂无算力节点，请先在算力节点页同步或添加" />
    </el-card>

    <el-row :gutter="20" class="charts-row">
      <el-col :xs="24" :lg="16">
        <el-card shadow="hover">
          <template #header>
            <span>近 7 天任务趋势</span>
          </template>
          <div ref="trendChartRef" class="chart" style="height: 280px"></div>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="8">
        <el-card shadow="hover">
          <template #header>
            <span>本机 GPU 使用率</span><span v-if="gpuUsage.mock" class="mock-badge">Mock</span>
          </template>
          <p v-if="gpuUsage.mock && gpuUsage.mock_reason" class="gpu-hint">{{ gpuUsage.mock_reason }}</p>
          <p v-else-if="gpuUsage.error" class="gpu-hint gpu-hint--error">{{ gpuUsage.error }}</p>
          <div v-if="gpuUsage.gpus?.length" class="gpu-gauges">
            <div v-for="g in gpuUsage.gpus" :key="g.index" class="gpu-item">
              <div class="gpu-heading">
                <span class="gpu-label">GPU {{ g.index }}</span>
              </div>
              <span v-if="g.name" class="gpu-name">{{ g.name }}</span>
              <div class="gpu-memory-heading">
                <span>计算使用率</span>
                <span class="gpu-utilization">{{ formatGpuUtilization(g) }}</span>
              </div>
              <el-progress
                :percentage="getGpuUtilization(g)"
                :color="getGpuProgressColor(g)"
                :stroke-width="14"
                :show-text="false"
              />
              <div v-if="g.memory_total_mb != null" class="gpu-memory">
                <div class="gpu-memory-heading">
                  <span>整卡显存占用</span>
                  <span>{{ getGpuMemoryUtilization(g) }}%</span>
                </div>
                <el-progress
                  :percentage="getGpuMemoryUtilization(g)"
                  color="#409eff"
                  :stroke-width="10"
                  :show-text="false"
                />
                <div class="gpu-mem">{{ formatGpuMemory(g) }}</div>
                <div v-if="formatGpuProcessList(g)" class="gpu-mem">{{ formatGpuProcessList(g) }}</div>
                <div v-if="modelWeightLabel(g)" class="gpu-mem gpu-mem--weight">{{ modelWeightLabel(g) }}</div>
                <div v-if="reservedMemoryHint(g)" class="gpu-mem gpu-mem--hint">{{ reservedMemoryHint(g) }}</div>
              </div>
            </div>
          </div>
          <div v-else class="gpu-empty">暂无 GPU 数据（需本机安装 nvidia-smi）</div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16" class="lists-row">
      <el-col :xs="24" :lg="8">
        <el-card shadow="hover">
          <template #header>
            <div class="card-head">
              <span>进行中的任务</span>
              <el-button link type="primary" @click="goTasks({ status: 'active' })">全部</el-button>
            </div>
          </template>
          <el-table v-if="workbench.running_tasks?.length" :data="workbench.running_tasks" size="small">
            <el-table-column prop="name" label="任务" min-width="120" show-overflow-tooltip>
              <template #default="{ row }">
                <router-link :to="{ path: '/tasks', query: { detail: row.id } }" class="row-link">{{ row.name }}</router-link>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="110">
              <template #default="{ row }">
                <el-tag size="small" :type="statusTagType(row.status)">{{ taskStatusLabel(row.status) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="进度" width="90">
              <template #default="{ row }">{{ Math.round(row.progress || 0) }}%</template>
            </el-table-column>
          </el-table>
          <p v-else class="empty-hint">当前没有进行中的任务</p>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="8">
        <el-card shadow="hover">
          <template #header>
            <div class="card-head">
              <span>失败待处理</span>
              <el-button link type="primary" @click="goTasks({ status: 'failed' })">全部</el-button>
            </div>
          </template>
          <el-table v-if="workbench.failed_tasks?.length" :data="workbench.failed_tasks" size="small">
            <el-table-column prop="name" label="任务" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">
                <router-link :to="{ path: '/tasks', query: { detail: row.id } }" class="row-link">{{ row.name }}</router-link>
              </template>
            </el-table-column>
            <el-table-column prop="error_message" label="原因" min-width="120" show-overflow-tooltip>
              <template #default="{ row }">{{ row.error_message || '-' }}</template>
            </el-table-column>
          </el-table>
          <p v-else class="empty-hint">没有失败任务</p>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="8">
        <el-card shadow="hover">
          <template #header>
            <div class="card-head">
              <span>待部署模型</span>
              <el-button link type="primary" @click="goModels({ deployed: 'false' })">全部</el-button>
            </div>
          </template>
          <el-table v-if="workbench.pending_deploy_models?.length" :data="workbench.pending_deploy_models" size="small">
            <el-table-column prop="name" label="模型" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">
                <router-link :to="{ path: '/models', query: { detail: row.id } }" class="row-link">{{ row.name }} {{ row.version }}</router-link>
              </template>
            </el-table-column>
          </el-table>
          <p v-else class="empty-hint">没有待部署模型</p>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import * as echarts from 'echarts'
import { Refresh } from '@element-plus/icons-vue'
import { dashboardApi } from '@/api'
import { statusTagType, taskStatusLabel } from '@/utils/status'
import {
  gpuMemoryPercent as calcGpuMemoryPercent,
  formatGpuMemory,
  formatGpuProcess,
  modelWeightLabel,
  reservedMemoryHint
} from '@/utils/gpu'

const router = useRouter()

const stats = ref({
  total_users: 0,
  total_tasks: 0,
  running_tasks: 0,
  completed_tasks: 0,
  failed_tasks: 0,
  total_datasets: 0,
  total_models: 0,
  deployed_models: 0,
  undeployed_models: 0,
  total_base_models: 0
})

const workbench = ref({
  running_tasks: [],
  failed_tasks: [],
  pending_deploy_models: [],
  gpu_matrix: [],
  gpu_used: 0,
  gpu_total: 0
})

const taskTrend = ref({ dates: [], counts: [] })
const gpuUsage = ref({ available: false, gpus: [] })
const trendChartRef = ref()
const refreshing = ref(false)
const lastUpdated = ref(null)
const lastUpdatedText = computed(() => {
  if (!lastUpdated.value) return ''
  return lastUpdated.value.toLocaleString('zh-CN', { hour12: false })
})
const REFRESH_MS = 15000
let pollTimer = null
let trendChart = null

function onChartResize() {
  trendChart?.resize()
}

function goTasks(query = {}) {
  router.push({ path: '/tasks', query })
}

function goModels(query = {}) {
  router.push({ path: '/models', query })
}

function getGpuUtilization(gpu) {
  const raw = gpu?.utilization_percent ?? gpu?.utilization ?? gpu?.gpu_utilization
  const value = typeof raw === 'string' ? Number.parseFloat(raw) : Number(raw)
  if (!Number.isFinite(value)) return 0
  return Math.max(0, Math.min(100, Math.round(value)))
}

function formatGpuUtilization(gpu) {
  return `${getGpuUtilization(gpu)}%`
}

function getGpuMemoryUtilization(gpu) {
  return calcGpuMemoryPercent(gpu)
}

function formatGpuProcessList(gpu) {
  const procs = Array.isArray(gpu?.processes) ? gpu.processes : []
  if (!procs.length) return ''
  return procs.map((p) => formatGpuProcess(p)).join(' · ')
}

function getGpuProgressColor(gpu) {
  const percent = getGpuUtilization(gpu)
  if (percent > 80) return '#f56c6c'
  if (percent > 60) return '#e6a23c'
  return '#67c23a'
}

async function loadData(silent = false) {
  if (!silent) refreshing.value = true
  try {
    const [s, t, g, w] = await Promise.all([
      dashboardApi.getStats(),
      dashboardApi.getTaskTrend(),
      dashboardApi.getGpuUsage(),
      dashboardApi.getWorkbench().catch(() => ({
        running_tasks: [],
        failed_tasks: [],
        pending_deploy_models: [],
        gpu_matrix: [],
        gpu_used: 0,
        gpu_total: 0
      }))
    ])
    stats.value = { ...stats.value, ...s }
    taskTrend.value = t
    const gpus = Array.isArray(g?.gpus) ? g.gpus : []
    workbench.value = {
      running_tasks: w.running_tasks || [],
      failed_tasks: w.failed_tasks || [],
      pending_deploy_models: w.pending_deploy_models || [],
      gpu_matrix: w.gpu_matrix || [],
      gpu_used: w.gpu_used || 0,
      gpu_total: w.gpu_total || 0
    }
    gpuUsage.value = {
      ...g,
      available: Boolean(g?.available) || gpus.length > 0,
      gpus: enrichGpusFromMatrix(gpus, workbench.value.gpu_matrix)
    }
    lastUpdated.value = new Date()
    await nextTick()
    renderTrendChart()
  } catch (e) {
    if (!silent) throw e
  } finally {
    refreshing.value = false
  }
}

async function refresh() {
  await loadData(false)
}

function enrichGpusFromMatrix(gpus, matrix) {
  const byIndex = {}
  for (const node of matrix || []) {
    for (const cell of node.gpus || []) {
      const models = (cell.occupants || []).filter((o) => o.kind === 'model')
      if (!models.length) continue
      const size = models.reduce((sum, o) => sum + (Number(o.size_gb) || 0), 0)
      const gmus = models.map((o) => Number(o.gpu_memory_utilization)).filter((n) => Number.isFinite(n) && n > 0)
      byIndex[cell.index] = {
        model_size_gb: size > 0 ? Number(size.toFixed(2)) : null,
        gpu_memory_utilization: gmus.length ? Math.max(...gmus) : null
      }
    }
  }
  return gpus.map((gpu) => {
    const extra = byIndex[gpu.index] || {}
    return {
      ...gpu,
      model_size_gb: gpu.model_size_gb ?? extra.model_size_gb,
      gpu_memory_utilization: gpu.gpu_memory_utilization ?? extra.gpu_memory_utilization
    }
  })
}

function renderTrendChart() {
  if (!trendChartRef.value) return
  if (!trendChart) {
    trendChart = echarts.init(trendChartRef.value)
    window.addEventListener('resize', onChartResize)
  }
  const labels = (taskTrend.value.dates || []).map((d) => d.slice(5))
  trendChart.setOption({
    tooltip: { trigger: 'axis' },
    grid: { left: 50, right: 20, top: 30, bottom: 40 },
    xAxis: { type: 'category', data: labels, boundaryGap: false },
    yAxis: { type: 'value', name: '任务数', minInterval: 1 },
    series: [
      { type: 'line', data: taskTrend.value.counts, smooth: true, areaStyle: { opacity: 0.3 }, lineStyle: { width: 2 } }
    ]
  })
}

onMounted(async () => {
  await loadData()
  pollTimer = setInterval(() => loadData(true), REFRESH_MS)
})

onUnmounted(() => {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
  window.removeEventListener('resize', onChartResize)
  if (trendChart) {
    trendChart.dispose()
    trendChart = null
  }
})
</script>

<style scoped>
.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}
.updated-at {
  font-size: 12px;
  color: var(--text-secondary);
}
.stats-row {
  margin-bottom: 16px;
}
.stat-card {
  margin-bottom: 16px;
}
.stat-card.is-clickable {
  cursor: pointer;
}
.stat-content {
  display: flex;
  align-items: center;
  gap: 14px;
}
.stat-value {
  font-size: 22px;
  font-weight: 600;
  color: var(--text-primary);
}
.stat-label {
  font-size: 13px;
  color: var(--text-secondary);
}
.matrix-card,
.charts-row,
.lists-row {
  margin-bottom: 16px;
}
.lists-row .el-card {
  margin-bottom: 16px;
}
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.card-head-hint {
  font-size: 12px;
  color: var(--text-secondary);
  font-weight: 400;
}
.gpu-matrix {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.matrix-node-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.matrix-node-name {
  font-weight: 600;
  color: var(--text-primary);
  text-decoration: none;
}
.matrix-used {
  font-size: 12px;
  color: var(--text-secondary);
}
.matrix-gpus {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.gpu-cell {
  min-width: 160px;
  flex: 1;
  max-width: 240px;
  border: 1px solid var(--border-color);
  border-radius: 8px;
  padding: 8px 10px;
  background: var(--bg-page);
}
.gpu-cell.is-busy {
  border-color: #f59e0b;
  background: rgba(245, 158, 11, 0.08);
}
.gpu-cell.is-free {
  border-style: dashed;
}
.gpu-cell-idx {
  font-size: 12px;
  color: var(--text-secondary);
  margin-bottom: 4px;
  display: flex;
  justify-content: space-between;
  gap: 8px;
}
.gpu-cell-mem {
  color: var(--text-regular);
}
.gpu-cell-bar {
  margin: 4px 0 6px;
}
.gpu-occupant {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
}
.gpu-eta {
  flex-basis: 100%;
  font-size: 11px;
  color: var(--text-secondary);
}
.gpu-link,
.row-link {
  color: var(--color-primary);
  text-decoration: none;
  font-size: 13px;
}
.gpu-cell-empty {
  font-size: 12px;
  color: var(--text-secondary);
}
.empty-hint {
  margin: 0;
  padding: 12px 0;
  color: var(--text-secondary);
  font-size: 13px;
}
.charts-row {
  margin-bottom: 20px;
}
.chart {
  min-height: 280px;
}
.gpu-gauges {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.gpu-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.gpu-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.gpu-label {
  font-size: 13px;
  color: var(--text-secondary);
}
.gpu-utilization {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-color-success);
}
.gpu-name {
  font-size: 12px;
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.gpu-memory {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.gpu-memory-heading {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: var(--text-secondary);
}
.gpu-mem {
  font-size: 11px;
  color: var(--text-secondary);
}
.gpu-mem--weight {
  color: var(--text-primary);
}
.gpu-mem--hint {
  line-height: 1.4;
}
.gpu-empty {
  color: var(--text-secondary);
  font-size: 13px;
  padding: 16px 0;
}
.mock-badge {
  margin-left: 8px;
  font-size: 12px;
  color: var(--el-color-warning);
}
.gpu-hint {
  margin: 0 0 12px;
  font-size: 12px;
  color: var(--el-color-warning);
}
.gpu-hint--error {
  color: var(--el-color-danger);
}
</style>
