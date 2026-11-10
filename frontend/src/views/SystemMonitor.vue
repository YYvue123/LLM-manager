<template>
  <div class="system-monitor">
    <div class="page-header" style="justify-content: flex-end">
      <div class="header-actions">
        <el-tag type="info" size="small">{{ stats?.system?.platform || '-' }} / {{ stats?.system?.hostname || '-' }}</el-tag>
        <el-button :loading="refreshing" size="small" @click="loadData">
          <el-icon v-if="!refreshing"><RefreshRight /></el-icon>
          刷新
        </el-button>
        <el-checkbox v-model="autoRefresh" size="small">自动刷新 ({{ refreshInterval }}s)</el-checkbox>
      </div>
    </div>

    <template v-if="loading && !stats">
      <div class="loading-wrap"><el-icon class="is-loading" :size="32"><Loading /></el-icon><p>加载中...</p></div>
    </template>
    <template v-else-if="stats">
      <!-- 系统概览 -->
      <el-card class="section-card" shadow="hover">
        <template #header>
          <span>系统信息</span>
        </template>
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="操作系统">{{ stats.system.platform }} {{ stats.system.platform_release }}</el-descriptions-item>
          <el-descriptions-item label="主机名">{{ stats.system.hostname }}</el-descriptions-item>
          <el-descriptions-item label="架构">{{ stats.system.architecture }}</el-descriptions-item>
          <el-descriptions-item label="处理器">{{ stats.system.processor || '-' }}</el-descriptions-item>
          <el-descriptions-item label="启动时间">{{ stats.boot_time || '-' }}</el-descriptions-item>
          <el-descriptions-item label="进程数">{{ stats.process_count ?? '-' }}</el-descriptions-item>
          <el-descriptions-item v-if="stats.load_avg" label="负载 (1/5/15 min)">{{ stats.load_avg.join(' / ') }}</el-descriptions-item>
        </el-descriptions>
      </el-card>

      <!-- CPU -->
      <el-card class="section-card" shadow="hover">
        <template #header>
          <span>CPU</span>
          <span v-if="stats.cpu && !stats.cpu.error" class="header-extra">
            {{ stats.cpu.physical_cores }} 物理核 / {{ stats.cpu.logical_cores }} 逻辑核
            <template v-if="stats.cpu.freq_mhz"> | {{ stats.cpu.freq_mhz }} MHz</template>
          </span>
        </template>
        <div v-if="stats.cpu?.error" class="error-msg">{{ stats.cpu.error }}</div>
        <template v-else-if="stats.cpu">
          <div class="metric-row">
            <span class="metric-label">总体使用率</span>
            <el-progress :percentage="stats.cpu.usage_percent" :stroke-width="12" :format="(p) => p + '%'" />
          </div>
          <div v-if="stats.cpu.per_cpu?.length" class="per-cpu">
            <div v-for="(p, i) in stats.cpu.per_cpu" :key="i" class="per-cpu-item">
              <span class="cpu-idx">CPU {{ i }}</span>
              <el-progress :percentage="p" :stroke-width="8" :show-text="false" />
            </div>
          </div>
        </template>
      </el-card>

      <!-- 内存 -->
      <el-row :gutter="16">
        <el-col :xs="24" :md="12">
          <el-card class="section-card" shadow="hover">
            <template #header><span>内存</span></template>
            <div v-if="stats.memory?.error" class="error-msg">{{ stats.memory.error }}</div>
            <template v-else-if="stats.memory">
              <div class="metric-row">
                <el-progress type="dashboard" :percentage="stats.memory.percent" />
              </div>
              <el-descriptions :column="1" size="small" border>
                <el-descriptions-item label="总计">{{ stats.memory.total_gb }} GB</el-descriptions-item>
                <el-descriptions-item label="已用">{{ stats.memory.used_gb }} GB</el-descriptions-item>
                <el-descriptions-item label="可用">{{ stats.memory.available_gb }} GB</el-descriptions-item>
              </el-descriptions>
            </template>
          </el-card>
        </el-col>
        <el-col :xs="24" :md="12">
          <el-card class="section-card" shadow="hover">
            <template #header><span>Swap</span></template>
            <div v-if="stats.swap?.error" class="error-msg">{{ stats.swap.error }}</div>
            <div v-else-if="stats.swap && stats.swap.total_gb > 0">
              <div class="metric-row">
                <el-progress type="dashboard" :percentage="stats.swap.percent" />
              </div>
              <el-descriptions :column="1" size="small" border>
                <el-descriptions-item label="总计">{{ stats.swap.total_gb }} GB</el-descriptions-item>
                <el-descriptions-item label="已用">{{ stats.swap.used_gb }} GB</el-descriptions-item>
                <el-descriptions-item label="可用">{{ stats.swap.free_gb }} GB</el-descriptions-item>
              </el-descriptions>
            </div>
            <div v-else class="empty-hint">无 Swap 或不可用</div>
          </el-card>
        </el-col>
      </el-row>

      <!-- 磁盘 -->
      <el-card class="section-card" shadow="hover">
        <template #header>
          <span>磁盘</span>
          <span v-if="stats.disk_io && !stats.disk_io.error" class="header-extra">
            读 {{ formatBytes(stats.disk_io.read_bytes) }} / 写 {{ formatBytes(stats.disk_io.write_bytes) }}
          </span>
        </template>
        <div v-if="stats.disk?.error" class="error-msg">{{ stats.disk.error }}</div>
        <div v-else-if="stats.disk?.partitions?.length" class="disk-partitions">
          <div v-for="(p, i) in stats.disk.partitions" :key="i" class="partition-item">
            <div class="partition-head">
              <span class="partition-mount">{{ p.mountpoint || p.device }}</span>
              <span class="partition-fs">{{ p.fstype }}</span>
            </div>
            <el-progress :percentage="p.percent" :stroke-width="10" :format="(v) => v + '% | ' + p.used_gb + '/' + p.total_gb + ' GB'" />
          </div>
        </div>
        <div v-else class="empty-hint">无磁盘分区信息</div>
      </el-card>

      <!-- 网络 -->
      <el-card class="section-card" shadow="hover">
        <template #header><span>网络 IO</span></template>
        <div v-if="stats.network?.error" class="error-msg">{{ stats.network.error }}</div>
        <el-descriptions v-else-if="stats.network && Object.keys(stats.network).length" :column="2" border size="small">
          <el-descriptions-item label="发送">{{ formatBytes(stats.network.bytes_sent) }}</el-descriptions-item>
          <el-descriptions-item label="接收">{{ formatBytes(stats.network.bytes_recv) }}</el-descriptions-item>
          <el-descriptions-item label="发送包数">{{ stats.network.packets_sent ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="接收包数">{{ stats.network.packets_recv ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="错误(入/出)">{{ (stats.network.errin ?? '-') + ' / ' + (stats.network.errout ?? '-') }}</el-descriptions-item>
          <el-descriptions-item label="丢包(入/出)">{{ (stats.network.dropin ?? '-') + ' / ' + (stats.network.dropout ?? '-') }}</el-descriptions-item>
        </el-descriptions>
        <div v-else class="empty-hint">无网络统计</div>
      </el-card>

      <!-- GPU -->
      <el-card class="section-card" shadow="hover">
        <template #header>
          <span>NVIDIA GPU / 昇腾 NPU</span>
          <el-tag v-if="stats.gpu?.mock" type="warning" size="small">Mock</el-tag>
          <el-tag v-else-if="stats.gpu?.available" type="success" size="small">{{ stats.gpu.gpus?.length || 0 }} 块</el-tag>
          <el-tag v-else type="info" size="small">未检测到</el-tag>
        </template>
        <p v-if="stats.gpu?.mock && stats.gpu?.mock_reason" class="gpu-hint">{{ stats.gpu.mock_reason }}</p>
        <p v-else-if="stats.gpu?.error" class="gpu-hint gpu-hint--error">{{ stats.gpu.error }}</p>
        <div v-if="stats.gpu?.gpus?.length" class="gpu-grid">
          <div v-for="g in stats.gpu.gpus" :key="`${g.vendor || 'nvidia'}-${g.index}`" class="gpu-card">
            <div class="gpu-name">{{ g.vendor === 'ascend' ? 'NPU' : 'GPU' }} {{ g.index }}<span v-if="g.name"> · {{ g.name }}</span></div>
            <div class="gpu-metric">
              <div class="gpu-metric-heading"><span>整卡显存占用</span><strong>{{ gpuMemoryPercent(g) }}%</strong></div>
              <el-progress :percentage="gpuMemoryPercent(g)" :stroke-width="8" :show-text="false" />
              <span class="gpu-val">{{ formatGpuMemory(g) }}</span>
              <span v-if="formatGpuProcessList(g)" class="gpu-val">{{ formatGpuProcessList(g) }}</span>
              <span v-if="reservedMemoryHint(g)" class="gpu-val">{{ reservedMemoryHint(g) }}</span>
            </div>
            <div class="gpu-metric" v-if="g.utilization_percent != null">
              <div class="gpu-metric-heading"><span>计算使用率</span><strong>{{ gpuUtilization(g) }}%</strong></div>
              <el-progress :percentage="gpuUtilization(g)" :stroke-width="8" status="warning" :show-text="false" />
            </div>
            <div class="gpu-extra">
              <span v-if="g.temperature_c != null">温度 {{ g.temperature_c }}°C</span>
              <span v-if="g.power_w != null">功率 {{ g.power_w }}W</span>
            </div>
          </div>
        </div>
        <div v-else class="empty-hint">暂无本机 NVIDIA GPU 或昇腾 NPU 数据</div>
      </el-card>

      <!-- 传感器 (温度/风扇) -->
      <el-card v-if="sensorsData.length" class="section-card" shadow="hover">
        <template #header><span>传感器</span></template>
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item v-for="(item, i) in sensorsData" :key="i" :label="item.label">
            {{ item.value }}
          </el-descriptions-item>
        </el-descriptions>
      </el-card>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { Loading, RefreshRight } from '@element-plus/icons-vue'
import { systemApi } from '@/api'
import { gpuMemoryPercent as calcGpuMemoryPercent, formatGpuMemory, formatGpuProcess, reservedMemoryHint } from '@/utils/gpu'

const loading = ref(true)
const refreshing = ref(false)
const stats = ref(null)
const autoRefresh = ref(true)
const refreshInterval = ref(5)
let timer = null

const sensorsData = computed(() => {
  const s = stats.value?.sensors
  if (!s) return []
  const rows = []
  if (s.temperatures) {
    for (const [name, entries] of Object.entries(s.temperatures)) {
      for (const t of entries) {
        rows.push({ label: `温度 ${name} ${t.label}`, value: `${t.current}°C` })
      }
    }
  }
  if (s.fans) {
    for (const [name, entries] of Object.entries(s.fans)) {
      for (const f of entries) {
        rows.push({ label: `风扇 ${name} ${f.label}`, value: `${f.current} RPM` })
      }
    }
  }
  return rows
})

function formatBytes(n) {
  if (n == null || isNaN(n)) return '-'
  const u = ['B', 'KB', 'MB', 'GB', 'TB']
  let i = 0
  while (n >= 1024 && i < u.length - 1) {
    n /= 1024
    i++
  }
  return n.toFixed(2) + ' ' + u[i]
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
  if (!stats.value && loading.value) loading.value = true
  else refreshing.value = true
  try {
    stats.value = await systemApi.getStats()
  } catch (e) {
    stats.value = null
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

watch([autoRefresh, refreshInterval], ([v]) => {
  if (v) startTimer()
  else clearTimer()
}, { immediate: false })

function startTimer() {
  clearTimer()
  timer = setInterval(loadData, refreshInterval.value * 1000)
}

function clearTimer() {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
}

onMounted(() => {
  loadData()
  if (autoRefresh.value) startTimer()
})

onUnmounted(clearTimer)
</script>

<style scoped>
.system-monitor {
  max-width: 1200px;
}
.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
  flex-wrap: wrap;
  gap: 12px;
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}
.section-card {
  margin-bottom: 20px;
}
.section-card :deep(.el-card__header) {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.header-extra {
  font-size: 12px;
  color: var(--text-secondary);
}
.loading-wrap {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 60px;
  color: var(--text-secondary);
}
.error-msg {
  color: var(--el-color-danger);
  font-size: 13px;
}
.empty-hint {
  color: var(--text-placeholder);
  font-size: 13px;
}
.metric-row {
  margin-bottom: 16px;
}
.metric-row .metric-label {
  display: block;
  margin-bottom: 6px;
  font-size: 13px;
  color: var(--text-secondary);
}
.per-cpu {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 12px;
  margin-top: 16px;
}
.per-cpu-item {
  display: flex;
  align-items: center;
  gap: 8px;
}
.cpu-idx {
  font-size: 12px;
  min-width: 50px;
  color: var(--text-secondary);
}
.partition-item {
  margin-bottom: 16px;
}
.partition-item:last-child {
  margin-bottom: 0;
}
.partition-head {
  display: flex;
  justify-content: space-between;
  margin-bottom: 6px;
  font-size: 13px;
}
.partition-mount {
  font-weight: 500;
}
.partition-fs {
  color: var(--text-secondary);
}
.gpu-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 16px;
}
.gpu-card {
  padding: 12px;
  background: var(--el-fill-color-light);
  border-radius: var(--radius-md);
}
.gpu-name {
  font-weight: 600;
  margin-bottom: 12px;
  font-size: 14px;
}
.gpu-metric {
  margin-bottom: 10px;
}
.gpu-metric-heading {
  display: flex;
  justify-content: space-between;
  margin-bottom: 5px;
}
.gpu-metric-heading strong {
  color: var(--el-text-color-primary);
  font-weight: 600;
}
.gpu-metric span {
  font-size: 12px;
  color: var(--text-secondary);
}
.gpu-val {
  display: block;
  margin-top: 4px;
}
.gpu-extra {
  margin-top: 8px;
  font-size: 12px;
  color: var(--text-secondary);
}
.gpu-extra span {
  margin-right: 12px;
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
