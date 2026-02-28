<template>
  <div class="dashboard">
    <div class="page-header">
      <h2 class="page-title">仪表盘</h2>
    </div>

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
            <span>GPU 使用率 (Mock)</span>
          </template>
          <div class="gpu-gauges">
            <div v-for="(val, key) in gpuUsage" :key="key" class="gpu-item">
              <span class="gpu-label">{{ key.replace('gpu_', 'GPU ') }}</span>
              <el-progress
                :percentage="val"
                :color="val > 80 ? '#f56c6c' : val > 60 ? '#e6a23c' : '#67c23a'"
                :stroke-width="14"
              />
            </div>
          </div>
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
const gpuUsage = ref({ gpu_0: 0, gpu_1: 0, gpu_2: 0, gpu_3: 0, gpu_4: 0, gpu_5: 0 })
const trendChartRef = ref()

async function loadData() {
  const [s, t, g] = await Promise.all([
    dashboardApi.getStats(),
    dashboardApi.getTaskTrend(),
    dashboardApi.getGpuUsage()
  ])
  stats.value = { ...stats.value, ...s }
  taskTrend.value = t
  gpuUsage.value = g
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
.gpu-label {
  font-size: 13px;
  color: var(--text-secondary);
}
</style>
