<template>
  <div class="models-page">
    <div class="page-header">
      <h2 class="page-title">微调模型管理</h2>
    </div>
    <el-card>
      <div class="toolbar">
        <el-input
          v-model="search"
          placeholder="搜索模型名称、基础模型或 lineage"
          clearable
          style="width: 280px"
          @input="loadData"
        />
      </div>
      <el-table v-loading="loading" :data="items" stripe>
        <template #empty>
          <EmptyState type="model" />
        </template>
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="name" label="名称" min-width="160" />
        <el-table-column prop="root_base_name" label="根基础模型" width="140" />
        <el-table-column prop="version" label="版本" width="100" />
        <el-table-column prop="size_gb" label="模型大小" width="100">
          <template #default="{ row }">{{ row.size_gb }} GB</template>
        </el-table-column>
        <el-table-column prop="lineage" label="Lineage" min-width="220" show-overflow-tooltip />
        <el-table-column prop="deployed" label="部署状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.deployed ? 'success' : 'info'">{{ row.deployed ? '已部署' : '未部署' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="180">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="created_by_username" label="创建人" width="100">
          <template #default="{ row }">{{ row.created_by_username || '-' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="280" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row.id)">查看</el-button>
            <el-button v-if="userStore.hasPermission('model:deploy') && !row.deployed" link type="success" :loading="deployingId === row.id" @click="handleDeploy(row)">一键部署</el-button>
            <el-button v-else-if="userStore.hasPermission('model:undeploy') && row.deployed" link type="warning" @click="handleUndeploy(row)">停止部署</el-button>
            <el-button v-if="row.deployed && row.endpoint" link type="info" @click="copyEndpoint(row.endpoint)">复制 endpoint</el-button>
            <el-popconfirm
              v-if="userStore.hasPermission('model:delete')"
              title="确定要删除该微调模型吗？"
              confirm-button-text="删除"
              cancel-button-text="取消"
              @confirm="confirmDeleteById(row.id)"
            >
              <template #reference>
                <el-button link type="danger">删除</el-button>
              </template>
            </el-popconfirm>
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
        @change="loadData"
      />
    </el-card>

    <!-- 详情弹窗 -->
    <el-dialog v-model="showDetail" title="微调模型详情" width="640px" @opened="drawMetricsChart">
      <template v-if="detail">
        <el-descriptions :column="1" border>
        <el-descriptions-item label="ID">{{ detail.id }}</el-descriptions-item>
        <el-descriptions-item label="名称">{{ detail.name }}</el-descriptions-item>
        <el-descriptions-item label="根基础模型">{{ detail.root_base_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="版本">{{ detail.version }}</el-descriptions-item>
        <el-descriptions-item label="模型大小">{{ detail.size_gb }} GB</el-descriptions-item>
        <el-descriptions-item label="Lineage">{{ detail.lineage || '-' }}</el-descriptions-item>
        <el-descriptions-item label="部署状态">
          <el-tag :type="detail.deployed ? 'success' : 'info'">{{ detail.deployed ? '已部署' : '未部署' }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item v-if="detail.deployed" label="Endpoint">{{ detail.endpoint }}</el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ formatDate(detail.created_at) }}</el-descriptions-item>
        <el-descriptions-item label="创建人">{{ detail.created_by_username || '-' }}</el-descriptions-item>
        </el-descriptions>
        <div v-if="detail.training_config && Object.keys(detail.training_config).length" class="detail-section">
          <h4>训练参数</h4>
          <el-descriptions :column="2" border size="small">
            <el-descriptions-item v-for="(val, key) in detail.training_config" :key="key" :label="formatTrainingParamLabel(key)">
              {{ formatTrainingParamValue(val) }}
            </el-descriptions-item>
          </el-descriptions>
        </div>
        <div v-if="detail.loss_history && detail.loss_history.length" class="detail-section">
          <h4>训练 Metrics（Loss 曲线）</h4>
          <div ref="metricsChartRef" class="chart" style="height: 220px"></div>
        </div>
      </template>
    </el-dialog>

  </div>
</template>

<script setup>
import { ref, onMounted, nextTick } from 'vue'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { modelsApi } from '@/api'
import EmptyState from '@/components/EmptyState.vue'

const userStore = useUserStore()
const loading = ref(false)
const deployingId = ref(null)
const metricsChartRef = ref()
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const search = ref('')

const showDetail = ref(false)
const detail = ref(null)
const deleting = ref(false)

function formatDate(s) {
  if (!s) return '-'
  return new Date(s).toLocaleString('zh-CN')
}

const TRAINING_PARAM_LABELS = {
  learning_rate: '学习率',
  warmup_ratio: '预热比例',
  lr_scheduler_type: '学习率调度',
  per_device_train_batch_size: 'Batch Size',
  gradient_accumulation_steps: '梯度累积步数',
  num_train_epochs: '训练轮数',
  max_seq_length: '最大序列长度',
  weight_decay: '权重衰减',
  lora_r: 'LoRA Rank',
  lora_alpha: 'LoRA Alpha',
  lora_dropout: 'LoRA Dropout',
  seed: '随机种子',
  bf16: 'BF16',
  fp16: 'FP16'
}

function formatTrainingParamLabel(key) {
  return TRAINING_PARAM_LABELS[key] || key
}

function formatTrainingParamValue(val) {
  if (typeof val === 'boolean') return val ? '是' : '否'
  if (typeof val === 'number' && val < 0.001 && val > 0) return val.toExponential(2)
  return String(val)
}

async function loadData() {
  loading.value = true
  try {
    const res = await modelsApi.list({
      page: page.value,
      page_size: pageSize.value,
      search: search.value
    })
    items.value = res.items
    total.value = res.total
  } finally {
    loading.value = false
  }
}

async function openDetail(id) {
  detail.value = await modelsApi.get(id)
  showDetail.value = true
}

function drawMetricsChart() {
  if (!metricsChartRef.value || !detail.value?.loss_history?.length) return
  nextTick(() => {
    const chart = echarts.getInstanceByDom(metricsChartRef.value) || echarts.init(metricsChartRef.value)
    chart.setOption({
      xAxis: { type: 'category', data: detail.value.loss_history.map((_, i) => i + 1), name: 'Step' },
      yAxis: { type: 'value', name: 'Loss' },
      series: [{ type: 'line', data: detail.value.loss_history, smooth: true }]
    }, true)
  })
}

async function handleDeploy(row) {
  deployingId.value = row.id
  try {
    const res = await modelsApi.deploy(row.id)
    ElMessage.success('部署成功')
    loadData()
    if (res.endpoint) copyEndpoint(res.endpoint)
  } catch (_) {}
  finally {
    deployingId.value = null
  }
}

async function handleUndeploy(row) {
  try {
    await modelsApi.undeploy(row.id)
    ElMessage.success('已停止部署')
    loadData()
  } catch (_) {}
}

function copyEndpoint(endpoint) {
  navigator.clipboard.writeText(endpoint).then(() => {
    ElMessage.success('Endpoint 已复制到剪贴板')
  }).catch(() => {
    ElMessage.error('复制失败')
  })
}

function handleDelete(row) {
  deleteTarget.value = row
  showDelete.value = true
}

async function confirmDeleteById(id) {
  deleting.value = true
  try {
    await modelsApi.delete(id)
    ElMessage.success('删除成功')
    loadData()
  } finally {
    deleting.value = false
  }
}

onMounted(loadData)
</script>

<style scoped>
.toolbar { margin-bottom: 16px; }
.pagination { margin-top: 16px; justify-content: flex-end; }
.detail-section { margin-top: 20px; }
.detail-section h4 { margin: 0 0 12px; font-size: 14px; color: var(--text-secondary); }
.chart { min-height: 200px; }
</style>
