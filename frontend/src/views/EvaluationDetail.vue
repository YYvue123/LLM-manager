<template>
  <div class="evaluation-detail-page">
    <div class="page-header">
      <el-button link type="primary" @click="router.push({ name: 'Evaluations' })">
        <el-icon><ArrowLeft /></el-icon>
        返回列表
      </el-button>
      <h2 class="page-title">{{ detail?.name || '评估报告' }}</h2>
    </div>
    <el-card v-loading="loading">
      <template v-if="detail">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="ID">{{ detail.id }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="statusType(detail.status)">{{ evalStatusLabel(detail.status) }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="目标类型">{{ detail.target_type === 'model' ? '微调模型' : '任务 Checkpoint' }}</el-descriptions-item>
          <el-descriptions-item label="评估集">{{ detail.dataset_name }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.target_type === 'model'" label="模型 ID">{{ detail.model_id }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.target_type === 'checkpoint'" label="任务 / 步数">#{{ detail.task_id }} / step {{ detail.checkpoint_step }}</el-descriptions-item>
          <el-descriptions-item label="进度">
            <el-progress v-if="detail.status === 'running'" :percentage="Math.min(100, Math.round(Number(detail.progress) || 0))" />
            <span v-else>{{ detail.status === 'completed' ? '100%' : '-' }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ formatDate(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.report?.inference_mode" label="推理来源">
            {{ detail.report.inference_mode === 'real' ? '真实模型' : '模拟输出' }}
            <span v-if="detail.report.serving_name">（{{ detail.report.serving_name }}）</span>
          </el-descriptions-item>
          <el-descriptions-item v-if="detail.error_message" label="错误信息" :span="2">
            <span class="error-msg">{{ detail.error_message }}</span>
          </el-descriptions-item>
        </el-descriptions>

        <div v-if="detail.status === 'running'" class="action-row">
          <el-button type="warning" @click="handleStop">停止评估</el-button>
        </div>

        <template v-if="Object.keys(numericReport).length">
          <h3 class="section-title">汇总指标</h3>
          <div class="report-cards">
            <el-card v-for="(val, key) in numericReport" :key="key" shadow="hover" class="metric-card">
              <template #header>
                <span class="metric-label">{{ formatMetricLabel(key) }}</span>
              </template>
              <div class="metric-value">{{ typeof val === 'number' ? (Number.isInteger(val) ? val : val.toFixed(4)) : val }}</div>
            </el-card>
          </div>
        </template>

        <template v-if="detail.sample_results && Array.isArray(detail.sample_results) && detail.sample_results.length">
          <h3 class="section-title">样本预测（前 50 条）</h3>
          <el-table :data="detail.sample_results.slice(0, 50)" stripe border max-height="400">
            <el-table-column type="index" label="#" width="50" />
            <el-table-column prop="input_snippet" label="输入摘要" min-width="180" show-overflow-tooltip />
            <el-table-column prop="reference" label="参考" min-width="160" show-overflow-tooltip />
            <el-table-column prop="prediction" label="模型预测" min-width="160" show-overflow-tooltip />
          </el-table>
          <p v-if="detail.sample_results.length > 50" class="sample-hint">仅展示前 50 条，共 {{ detail.sample_results.length }} 条</p>
        </template>
      </template>
    </el-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft } from '@element-plus/icons-vue'
import { evaluationsApi } from '@/api'
import { evalStatusLabel, statusTagType } from '@/utils/status'

const route = useRoute()
const router = useRouter()
const loading = ref(true)
const detail = ref(null)
const numericReport = computed(() => {
  const r = detail.value?.report
  if (!r || typeof r !== 'object' || Array.isArray(r)) return {}
  return Object.fromEntries(Object.entries(r).filter(([, v]) => typeof v === 'number'))
})
let pollTimer = null

function statusType(s) {
  return statusTagType(s)
}

function formatDate(s) {
  if (!s) return '-'
  return new Date(s).toLocaleString('zh-CN')
}

function formatMetricLabel(key) {
  const labels = {
    bleu: 'BLEU',
    rouge1: 'ROUGE-1',
    rouge2: 'ROUGE-2',
    rougeL: 'ROUGE-L',
    accuracy: '准确率',
    exact_match: 'Exact Match',
    length_ratio_mean: '长度比(均值)',
    length_ratio_std: '长度比(标准差)',
    perplexity: 'Perplexity',
    evaluated_samples: '已评估样本'
  }
  return labels[key] || key
}

async function loadDetail() {
  const id = Number(route.params.id)
  if (!id) return
  try {
    const res = await evaluationsApi.get(id)
    detail.value = res
    if (res.status === 'running') startPoll()
    else stopPoll()
  } catch {
    detail.value = null
  } finally {
    loading.value = false
  }
}

function startPoll() {
  stopPoll()
  pollTimer = setInterval(loadDetail, 2000)
}

function stopPoll() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

async function handleStop() {
  if (!detail.value) return
  try {
    const res = await evaluationsApi.stop(detail.value.id)
    ElMessage.success(res?.message || '评估已终止')
    loadDetail()
  } catch (e) {
    ElMessage.error(e?.response?.data?.message || e?.message || '操作失败')
  }
}

onMounted(() => {
  loadDetail()
})
onUnmounted(() => {
  stopPoll()
})
</script>

<style scoped>
.evaluation-detail-page { padding: 0; }
.page-header { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
.page-title { margin: 0; font-size: 20px; }
.section-title { margin: 24px 0 12px; font-size: 16px; }
.report-cards { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 16px; }
.metric-card { width: 160px; }
.metric-label { font-size: 13px; color: var(--el-text-color-secondary); }
.metric-value { font-size: 20px; font-weight: 600; }
.error-msg { color: var(--el-color-danger); }
.action-row { margin-top: 16px; }
.sample-hint { margin-top: 8px; font-size: 12px; color: var(--el-text-color-secondary); }
</style>
