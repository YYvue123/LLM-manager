<template>
  <div class="dashboard">
    <!-- 概览卡片 -->
    <el-row :gutter="16" class="stats-row">
      <el-col :xs="24" :sm="12" :md="8" :lg="4">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-content">
            <el-icon :size="36" color="#409eff"><User /></el-icon>
            <div>
              <div class="stat-value">{{ stats.total_users }}</div>
              <div class="stat-label">总用户数</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="8" :lg="4">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-content">
            <el-icon :size="36" color="#909399"><VideoPlay /></el-icon>
            <div>
              <div class="stat-value">{{ stats.total_tasks }}</div>
              <div class="stat-label">总任务数</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="8" :lg="4">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-content">
            <el-icon :size="36" color="#e6a23c"><Loading /></el-icon>
            <div>
              <div class="stat-value">{{ stats.running_tasks }}</div>
              <div class="stat-label">运行中</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="8" :lg="4">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-content">
            <el-icon :size="36" color="#67c23a"><CircleCheck /></el-icon>
            <div>
              <div class="stat-value">{{ stats.completed_tasks }}</div>
              <div class="stat-label">成功任务</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="8" :lg="4">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-content">
            <el-icon :size="36" color="#f56c6c"><CircleClose /></el-icon>
            <div>
              <div class="stat-value">{{ stats.failed_tasks }}</div>
              <div class="stat-label">失败任务</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="8" :lg="4">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-content">
            <el-icon :size="36" color="#909399"><FolderOpened /></el-icon>
            <div>
              <div class="stat-value">{{ stats.total_datasets }}</div>
              <div class="stat-label">数据集</div>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16" class="stats-row">
      <el-col :xs="24" :sm="12" :md="8" :lg="6">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-content">
            <el-icon :size="36" color="#409eff"><Box /></el-icon>
            <div>
              <div class="stat-value">{{ stats.total_models }}</div>
              <div class="stat-label">微调模型总数</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="8" :lg="6">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-content">
            <el-icon :size="36" color="#67c23a"><Promotion /></el-icon>
            <div>
              <div class="stat-value">{{ stats.deployed_models }}</div>
              <div class="stat-label">已部署模型</div>
            </div>
          </div>
        </el-card>
      </el-col>
      <el-col :xs="24" :sm="12" :md="8" :lg="6">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-content">
            <el-icon :size="36" color="#909399"><Connection /></el-icon>
            <div>
              <div class="stat-value">{{ stats.total_base_models }}</div>
              <div class="stat-label">基础模型</div>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 图表区域 -->
    <el-row :gutter="20" class="charts-row">
      <el-col :xs="24" :lg="16">
        <el-card shadow="hover">
          <template #header>
            <span>近 7 天任务趋势</span>
          </template>
          <div ref="trendChartRef" class="chart" style="height: 320px"></div>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="8">
        <el-card shadow="hover">
          <template #header>
            <span>GPU 使用率</span><span v-if="gpuUsage.mock" class="mock-badge">Mock</span>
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
                  <span>显存使用率</span>
                  <span>{{ getGpuMemoryUtilization(g) }}%</span>
                </div>
                <el-progress
                  :percentage="getGpuMemoryUtilization(g)"
                  color="#409eff"
                  :stroke-width="10"
                  :show-text="false"
                />
                <div class="gpu-mem">
                  显存 {{ g.memory_used_mb != null ? Math.round(g.memory_used_mb) : 0 }} / {{ Math.round(g.memory_total_mb) }} MB
                </div>
              </div>
            </div>
          </div>
          <div v-else class="gpu-empty">暂无 GPU 数据（需本机安装 nvidia-smi）</div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import * as echarts from 'echarts'
import { dashboardApi } from '@/api'

const stats = ref({
  total_users: 0,
  total_tasks: 0,
  running_tasks: 0,
  completed_tasks: 0,
  failed_tasks: 0,
  total_datasets: 0,
  total_models: 0,
  deployed_models: 0,
  total_base_models: 0
})

const taskTrend = ref({ dates: [], counts: [] })
const gpuUsage = ref({ available: false, gpus: [] })
const trendChartRef = ref()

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
  const total = Number(gpu?.memory_total_mb)
  const used = Number(gpu?.memory_used_mb)
  if (!Number.isFinite(total) || !Number.isFinite(used) || total <= 0) return 0
  return Math.max(0, Math.min(100, Math.round((used / total) * 100)))
}

function getGpuProgressColor(gpu) {
  const percent = getGpuUtilization(gpu)
  if (percent > 80) return '#f56c6c'
  if (percent > 60) return '#e6a23c'
  return '#67c23a'
}

async function loadData() {
  const [s, t, g] = await Promise.all([
    dashboardApi.getStats(),
    dashboardApi.getTaskTrend(),
    dashboardApi.getGpuUsage()
  ])
  stats.value = { ...stats.value, ...s }
  taskTrend.value = t
  const gpus = Array.isArray(g?.gpus) ? g.gpus : []
  gpuUsage.value = { ...g, available: Boolean(g?.available) || gpus.length > 0, gpus }
}

function initChart() {
  if (!trendChartRef.value) return
  const chart = echarts.init(trendChartRef.value)
  const labels = taskTrend.value.dates.map((d) => d.slice(5))
  chart.setOption({
    tooltip: { trigger: 'axis' },
    grid: { left: 50, right: 20, top: 30, bottom: 40 },
    xAxis: { type: 'category', data: labels, boundaryGap: false },
    yAxis: { type: 'value', name: '任务数', minInterval: 1 },
    series: [
      { type: 'line', data: taskTrend.value.counts, smooth: true, areaStyle: { opacity: 0.3 }, lineStyle: { width: 2 } }
    ]
  })
  window.addEventListener('resize', () => chart.resize())
}

onMounted(async () => {
  await loadData()
  initChart()
})
</script>

<style scoped>
.stats-row {
  margin-bottom: 16px;
}
.stat-card {
  margin-bottom: 16px;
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
.charts-row {
  margin-bottom: 20px;
}
.chart {
  min-height: 320px;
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
