<template>
  <div class="experiments-page">
    <div class="page-header">
      <p class="page-desc">实验分组、同一数据集下多 run 对比、任务模板一键创建</p>
    </div>
    <el-tabs v-model="activeTab" type="card">
      <!-- 实验分组 -->
      <el-tab-pane v-if="userStore.hasPermission('experiment:list')" label="实验分组" name="group">
        <el-card>
          <div class="toolbar">
            <el-input v-model="expSearch" placeholder="搜索实验名称" clearable style="width: 200px" />
            <el-button v-if="userStore.hasPermission('experiment:create')" type="primary" @click="openExpForm()">新建实验</el-button>
          </div>
          <el-table v-loading="expLoading" :data="experiments" stripe>
            <el-table-column prop="id" label="ID" width="72" />
            <el-table-column prop="name" label="实验名称" min-width="160" />
            <el-table-column prop="description" label="说明" min-width="200" show-overflow-tooltip />
            <el-table-column prop="task_count" label="Run 数量" width="100" />
            <el-table-column prop="created_at" label="创建时间" width="170">
              <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="200" fixed="right">
              <template #default="{ row }">
                <div class="op-btns">
                  <el-button link type="primary" size="small" @click="viewExpTasks(row)">查看 Runs</el-button>
                  <el-button v-if="userStore.hasPermission('experiment:create')" link type="primary" size="small" @click="openExpForm(row)">编辑</el-button>
                  <el-popconfirm v-if="userStore.hasPermission('experiment:create')" title="确定删除该实验？任务将解除分组" @confirm="deleteExp(row)">
                    <template #reference>
                      <el-button link type="danger" size="small">删除</el-button>
                    </template>
                  </el-popconfirm>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
        <!-- 某实验下的任务列表 -->
        <el-dialog v-model="showExpTasks" title="实验 Runs" width="900px">
          <el-table :data="expTaskItems" stripe max-height="400">
            <el-table-column prop="id" label="ID" width="70" />
            <el-table-column prop="name" label="任务名称" min-width="140" />
            <el-table-column prop="source_name" label="训练源" width="140" />
            <el-table-column prop="dataset_name" label="数据集" width="100" />
            <el-table-column prop="status" label="状态" width="90">
              <template #default="{ row }">
                <el-tag :type="row.status === 'completed' ? 'success' : row.status === 'failed' ? 'danger' : 'info'" size="small">{{ taskStatusLabel(row.status) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="created_at" label="创建时间" width="165">
              <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="80">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="goTaskDetail(row.id)">详情</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-dialog>
        <el-dialog v-model="showExpForm" :title="expForm.id ? '编辑实验' : '新建实验'" width="480px" @close="resetExpForm">
          <el-form ref="expFormRef" :model="expForm" label-width="80px">
            <el-form-item label="名称" required>
              <el-input v-model="expForm.name" placeholder="实验名称" />
            </el-form-item>
            <el-form-item label="说明">
              <el-input v-model="expForm.description" type="textarea" rows="3" placeholder="选填" />
            </el-form-item>
          </el-form>
          <template #footer>
            <el-button @click="showExpForm = false">取消</el-button>
            <el-button type="primary" :loading="expSaving" @click="saveExp">保存</el-button>
          </template>
        </el-dialog>
      </el-tab-pane>

      <!-- 实验对比 -->
      <el-tab-pane v-if="userStore.hasPermission('experiment:list')" label="实验对比" name="compare">
        <el-card>
          <div class="toolbar">
            <el-select v-model="compareExperimentId" placeholder="按实验选择" clearable style="width: 220px" @change="loadCompareTasks">
              <el-option v-for="e in experimentOptions" :key="e.id" :label="e.name" :value="e.id" />
            </el-select>
            <el-select v-model="compareDatasetId" placeholder="按数据集选择" clearable style="width: 220px" @change="loadCompareTasks">
              <el-option v-for="d in datasetOptions" :key="d.id" :label="d.name" :value="d.id" />
            </el-select>
          </div>
          <p v-if="!compareExperimentId && !compareDatasetId" class="tip">选择实验或数据集后，将展示多 run 的超参与结果对比</p>
          <div v-if="compareItems.length" ref="compareChartRef" class="compare-chart" />
          <el-table v-loading="compareLoading" :data="compareItems" stripe>
            <el-table-column prop="name" label="Run 名称" min-width="140" />
            <el-table-column prop="source_name" label="训练源" width="130" />
            <el-table-column prop="dataset_name" label="数据集" width="100" />
            <el-table-column label="超参摘要" min-width="200">
              <template #default="{ row }">
                <span class="config-summary">{{ configSummary(row.training_config) }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="status" label="状态" width="88">
              <template #default="{ row }">
                <el-tag :type="row.status === 'completed' ? 'success' : row.status === 'failed' ? 'danger' : 'info'" size="small">{{ taskStatusLabel(row.status) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="指标" min-width="180">
              <template #default="{ row }">
                <span class="metrics-cell">{{ formatMetrics(row.mlflow_metrics) }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="created_at" label="创建时间" width="165">
              <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="80">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="goTaskDetail(row.id)">详情</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

      <!-- 任务模板 -->
      <el-tab-pane v-if="userStore.hasPermission('task_template:list')" label="任务模板" name="template">
        <el-card>
          <div class="toolbar">
            <el-input v-model="tplSearch" placeholder="搜索模板名称" clearable style="width: 200px" />
            <el-button v-if="userStore.hasPermission('task:create')" type="primary" @click="router.push('/tasks')">去任务管理创建任务并保存为模板</el-button>
          </div>
          <el-table v-loading="tplLoading" :data="templates" stripe>
            <el-table-column prop="id" label="ID" width="72" />
            <el-table-column prop="name" label="模板名称" min-width="160" />
            <el-table-column prop="description" label="说明" min-width="180" show-overflow-tooltip />
            <el-table-column label="配置摘要" min-width="200">
              <template #default="{ row }">
                <span class="config-summary">{{ configSummary(row.config?.training_config ?? row.config ?? {}) }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="updated_at" label="更新时间" width="170">
              <template #default="{ row }">{{ formatDate(row.updated_at) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="220" fixed="right">
              <template #default="{ row }">
                <div class="op-btns">
                  <el-button v-if="userStore.hasPermission('task:create')" link type="primary" size="small" @click="createTaskFromTemplate(row)">用此模板创建任务</el-button>
                  <el-button v-if="userStore.hasPermission('task_template:create')" link type="primary" size="small" @click="openTplForm(row)">编辑</el-button>
                  <el-popconfirm v-if="userStore.hasPermission('task_template:create')" title="确定删除该模板？" @confirm="deleteTpl(row)">
                    <template #reference>
                      <el-button link type="danger" size="small">删除</el-button>
                    </template>
                  </el-popconfirm>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
        <el-dialog v-model="showTplForm" title="编辑模板" width="500px" @close="resetTplForm">
          <el-form ref="tplFormRef" :model="tplForm" label-width="80px">
            <el-form-item label="名称" required>
              <el-input v-model="tplForm.name" placeholder="模板名称" />
            </el-form-item>
            <el-form-item label="说明">
              <el-input v-model="tplForm.description" type="textarea" rows="2" placeholder="选填" />
            </el-form-item>
          </el-form>
          <template #footer>
            <el-button @click="showTplForm = false">取消</el-button>
            <el-button type="primary" :loading="tplSaving" @click="saveTpl">保存</el-button>
          </template>
        </el-dialog>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, nextTick, watch } from 'vue'
import { useRouter } from 'vue-router'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { experimentsApi, taskTemplatesApi, tasksApi, datasetsApi } from '@/api'
import { taskStatusLabel } from '@/utils/status'

const router = useRouter()
const userStore = useUserStore()
const activeTab = ref('group')

// 实验分组
const expSearch = ref('')
const expLoading = ref(false)
const experiments = ref([])
const showExpForm = ref(false)
const expFormRef = ref(null)
const expSaving = ref(false)
const expForm = reactive({ id: null, name: '', description: '' })
const showExpTasks = ref(false)
const expTaskItems = ref([])
const experimentOptions = ref([])

function loadExperiments() {
  expLoading.value = true
  experimentsApi.list({ search: expSearch.value }).then((res) => {
    experiments.value = Array.isArray(res) ? res : []
  }).catch(() => { experiments.value = [] }).finally(() => { expLoading.value = false })
}

function openExpForm(row) {
  if (row) {
    expForm.id = row.id
    expForm.name = row.name
    expForm.description = row.description || ''
  } else {
    expForm.id = null
    expForm.name = ''
    expForm.description = ''
  }
  showExpForm.value = true
}

function resetExpForm() {
  expForm.id = null
  expForm.name = ''
  expForm.description = ''
}

function saveExp() {
  if (!expForm.name?.trim()) {
    ElMessage.warning('请输入实验名称')
    return
  }
  expSaving.value = true
  const payload = { name: expForm.name.trim(), description: expForm.description.trim() }
  const p = expForm.id ? experimentsApi.update(expForm.id, payload) : experimentsApi.create(payload)
  p.then(() => {
    ElMessage.success(expForm.id ? '已更新' : '已创建')
    showExpForm.value = false
    resetExpForm()
    loadExperiments()
    experimentsApi.listOptions().then((r) => { experimentOptions.value = r || [] })
  }).finally(() => { expSaving.value = false })
}

function deleteExp(row) {
  experimentsApi.delete(row.id).then(() => {
    ElMessage.success('已删除')
    loadExperiments()
    experimentsApi.listOptions().then((r) => { experimentOptions.value = r || [] })
  })
}

function viewExpTasks(row) {
  experimentsApi.getTasks(row.id).then((res) => {
    expTaskItems.value = res.items || []
    showExpTasks.value = true
  })
}

function goTaskDetail(id) {
  showExpTasks.value = false
  router.push(`/tasks?detail=${id}`)
}

// 实验对比
const compareExperimentId = ref(null)
const compareDatasetId = ref(null)
const compareLoading = ref(false)
const compareItems = ref([])
const compareChartRef = ref()
const datasetOptions = ref([])

function loadCompareTasks() {
  if (!compareExperimentId.value && !compareDatasetId.value) {
    compareItems.value = []
    return
  }
  compareLoading.value = true
  const params = { page: 1, page_size: 100 }
  if (compareExperimentId.value) params.experiment_id = compareExperimentId.value
  if (compareDatasetId.value) params.dataset_id = compareDatasetId.value
  tasksApi.list(params).then((res) => {
    const items = res.items || []
    const ids = items.map((t) => t.id)
    if (ids.length === 0) {
      compareItems.value = []
      compareLoading.value = false
      nextTick(() => drawCompareChart())
      return
    }
    Promise.all(ids.map((id) => tasksApi.get(id)))
      .then((details) => {
        compareItems.value = details.map((d) => ({
          id: d.id,
          name: d.name,
          source_name: d.source_name,
          dataset_name: d.dataset_name,
          status: d.status,
          training_config: d.training_config || {},
          mlflow_metrics: d.mlflow_metrics || {},
          created_at: d.created_at
        }))
        nextTick(() => drawCompareChart())
      })
      .finally(() => { compareLoading.value = false })
  }).catch(() => {
    compareItems.value = []
    compareLoading.value = false
  })
}

function configSummary(cfg) {
  if (!cfg || typeof cfg !== 'object') return '-'
  const parts = []
  if (cfg.use_lora !== undefined) {
    const lora = cfg.use_lora
      ? `LoRA r=${cfg.lora_r ?? '-'} α=${cfg.lora_alpha ?? '-'}${cfg.quantization_bits ? ` ${cfg.quantization_bits}bit` : ''}`
      : '全量'
    parts.push(lora)
  }
  if (cfg.learning_rate != null) parts.push(`lr=${typeof cfg.learning_rate === 'number' && cfg.learning_rate < 0.01 ? cfg.learning_rate.toExponential(1) : cfg.learning_rate}`)
  if (cfg.num_train_epochs != null) parts.push(`ep=${cfg.num_train_epochs}`)
  if (cfg.per_device_train_batch_size != null) parts.push(`bs=${cfg.per_device_train_batch_size}`)
  if (cfg.gradient_accumulation_steps != null) parts.push(`acc=${cfg.gradient_accumulation_steps}`)
  if (cfg.max_seq_length != null) parts.push(`len=${cfg.max_seq_length}`)
  if (cfg.warmup_ratio != null) parts.push(`warmup=${cfg.warmup_ratio}`)
  if (cfg.lr_scheduler_type != null) parts.push(`sched=${cfg.lr_scheduler_type}`)
  if (cfg.train_split_ratio != null && cfg.train_split_ratio !== 1) parts.push(`split=${cfg.train_split_ratio}`)
  if (cfg.seed != null) parts.push(`seed=${cfg.seed}`)
  return parts.length ? parts.join(' ') : '-'
}

/** 从 mlflow_metrics 取最终 train/eval loss 显示；后端为 arrays 或 final_* */
function formatMetrics(m) {
  if (!m || typeof m !== 'object') return '-'
  const trainArr = m.train_loss
  const evalArr = m.eval_loss
  let trainVal = m.final_train_loss
  if (trainVal == null && Array.isArray(trainArr) && trainArr.length) trainVal = trainArr[trainArr.length - 1]
  let evalVal = m.final_eval_loss
  if (evalVal == null && Array.isArray(evalArr) && evalArr.length) {
    const last = evalArr[evalArr.length - 1]
    evalVal = typeof last === 'object' && last && 'value' in last ? last.value : last
  }
  const t = trainVal != null ? Number(trainVal).toFixed(4) : '-'
  const e = evalVal != null ? Number(evalVal).toFixed(4) : '-'
  if (t === '-' && e === '-') return '-'
  return `train: ${t}  eval: ${e}`
}

function metricFinal(m, keyArr, keyFinal) {
  if (!m || typeof m !== 'object') return null
  if (m[keyFinal] != null) return Number(m[keyFinal])
  const arr = m[keyArr]
  if (Array.isArray(arr) && arr.length) {
    const last = arr[arr.length - 1]
    const val = typeof last === 'object' && last && 'value' in last ? last.value : last
    const n = Number(val)
    return Number.isFinite(n) ? n : null
  }
  return null
}

function drawCompareChart() {
  const el = compareChartRef.value
  if (!el) return
  const chart = echarts.getInstanceByDom(el) || echarts.init(el)
  const names = compareItems.value.map((r) => r.name)
  const train = compareItems.value.map((r) => metricFinal(r.mlflow_metrics, 'train_loss', 'final_train_loss'))
  const ev = compareItems.value.map((r) => metricFinal(r.mlflow_metrics, 'eval_loss', 'final_eval_loss'))
  if (!names.length) {
    chart.clear()
    return
  }
  chart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['Train Loss', 'Eval Loss'] },
    grid: { left: 48, right: 16, top: 36, bottom: 48 },
    xAxis: { type: 'category', data: names, name: 'Run', axisLabel: { rotate: names.length > 4 ? 20 : 0 } },
    yAxis: { type: 'value', name: 'Loss' },
    series: [
      { name: 'Train Loss', type: 'bar', data: train },
      { name: 'Eval Loss', type: 'bar', data: ev }
    ]
  }, true)
}

// 任务模板
const tplSearch = ref('')
const tplLoading = ref(false)
const templates = ref([])
const showTplForm = ref(false)
const tplFormRef = ref(null)
const tplSaving = ref(false)
const tplForm = reactive({ id: null, name: '', description: '' })

function loadTemplates() {
  tplLoading.value = true
  taskTemplatesApi.list({ search: tplSearch.value }).then((res) => {
    templates.value = Array.isArray(res) ? res : []
  }).catch(() => { templates.value = [] }).finally(() => { tplLoading.value = false })
}

function openTplForm(row) {
  tplForm.id = row.id
  tplForm.name = row.name
  tplForm.description = row.description || ''
  showTplForm.value = true
}

function resetTplForm() {
  tplForm.id = null
  tplForm.name = ''
  tplForm.description = ''
}

function saveTpl() {
  if (!tplForm.name?.trim()) {
    ElMessage.warning('请输入模板名称')
    return
  }
  tplSaving.value = true
  const payload = { name: tplForm.name.trim(), description: tplForm.description.trim() }
  taskTemplatesApi.update(tplForm.id, payload).then(() => {
    ElMessage.success('已更新')
    showTplForm.value = false
    resetTplForm()
    loadTemplates()
  }).finally(() => { tplSaving.value = false })
}

function deleteTpl(row) {
  taskTemplatesApi.delete(row.id).then(() => {
    ElMessage.success('已删除')
    loadTemplates()
  })
}

function createTaskFromTemplate(row) {
  router.push(`/tasks?fromTemplate=${row.id}`)
}

function formatDate(v) {
  if (!v) return '-'
  return new Date(v).toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

onMounted(() => {
  if (userStore.hasPermission('experiment:list')) {
    activeTab.value = 'group'
    loadExperiments()
    experimentsApi.listOptions().then((r) => { experimentOptions.value = r || [] })
    datasetsApi.list({ page: 1, page_size: 100 }).then((r) => {
      datasetOptions.value = (r.items || []).map((d) => ({ id: d.id, name: d.name }))
    }).catch(() => { datasetOptions.value = [] })
  } else if (userStore.hasPermission('task_template:list')) {
    activeTab.value = 'template'
  }
  if (userStore.hasPermission('task_template:list')) {
    loadTemplates()
  }
})

let expSearchTimer = null
let tplSearchTimer = null
watch(expSearch, () => {
  clearTimeout(expSearchTimer)
  expSearchTimer = setTimeout(() => loadExperiments(), 300)
})
watch(tplSearch, () => {
  clearTimeout(tplSearchTimer)
  tplSearchTimer = setTimeout(() => loadTemplates(), 300)
})
</script>

<style scoped>
.experiments-page .page-header { margin-bottom: 16px; }
.experiments-page .page-desc { margin: 4px 0 0; font-size: 13px; color: var(--text-secondary); }
.experiments-page .toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin-bottom: 16px; }
.experiments-page .tip { color: var(--text-secondary); font-size: 13px; margin: 8px 0; }
.experiments-page .config-summary { font-size: 12px; color: var(--text-secondary); }
.experiments-page .metrics-cell { font-size: 12px; white-space: nowrap; }
.compare-chart { height: 280px; margin-bottom: 16px; }
</style>
