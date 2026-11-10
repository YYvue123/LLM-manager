<template>
  <div class="evaluations-page">
    <div class="page-header" style="justify-content: flex-end">
      <el-button v-if="userStore.hasPermission('model:evaluate')" type="primary" @click="openCreate">
        <el-icon><Plus /></el-icon>
        发起评估
      </el-button>
    </div>
    <el-card>
      <div class="toolbar">
        <el-input v-model="search" placeholder="搜索评估名称" clearable style="width: 220px" />
        <el-select v-model="statusFilter" placeholder="状态" clearable style="width: 120px">
          <el-option label="全部" value="" />
          <el-option label="待执行" value="pending" />
          <el-option label="运行中" value="running" />
          <el-option label="已完成" value="completed" />
          <el-option label="失败" value="failed" />
          <el-option label="已取消" value="cancelled" />
        </el-select>
      </div>
      <el-table v-loading="loading" :data="items" stripe>
        <template #empty>
          <EmptyState type="default" title="暂无评估" description="在微调模型或任务 Checkpoint 上发起评估，查看 BLEU/ROUGE 等指标" :action-text="userStore.hasPermission('model:evaluate') ? '发起评估' : ''" :show-action="!!userStore.hasPermission('model:evaluate')" @action="openCreate" />
        </template>
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="name" label="名称" min-width="200" show-overflow-tooltip />
        <el-table-column prop="target_type" label="目标类型" width="120">
          <template #default="{ row }">
            {{ row.target_type === 'model' ? '微调模型' : 'Checkpoint' }}
          </template>
        </el-table-column>
        <el-table-column prop="dataset_name" label="评估集" width="140" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)">{{ evalStatusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="progress" label="进度" width="120">
          <template #default="{ row }">
            <el-progress v-if="row.status === 'running'" :percentage="Math.min(100, Math.round(Number(row.progress) || 0))" />
            <span v-else>{{ row.status === 'completed' ? '100%' : '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="170">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <div class="op-btns">
              <el-button link type="primary" size="small" @click="openDetail(row.id)">查看报告</el-button>
              <el-button v-if="row.status === 'running'" link type="warning" size="small" @click="handleStop(row)">停止</el-button>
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
        @change="loadData"
      />
    </el-card>

    <!-- 发起评估抽屉 -->
    <el-drawer v-model="showCreateDrawer" title="发起评估" size="520px" :close-on-click-modal="false">
      <EvaluationForm
        ref="evalFormRef"
        :model-options="modelOptions"
        :task-options="taskOptions"
        :dataset-options="datasetOptions"
        :checkpoint-steps="createCheckpointSteps"
        :best-checkpoint-step="createBestCheckpointStep"
        @task-change="onTaskChangeForCreate"
        @submit="onCreateSubmit"
      />
      <template #footer>
        <el-button @click="showCreateDrawer = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="submitCreate">确定</el-button>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { evaluationsApi, datasetsApi, modelsApi, tasksApi } from '@/api'
import EmptyState from '@/components/EmptyState.vue'
import EvaluationForm from '@/components/EvaluationForm.vue'
import { evalStatusLabel, statusTagType } from '@/utils/status'

const router = useRouter()
const userStore = useUserStore()
const loading = ref(false)
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const statusFilter = ref('')
const search = ref('')
const listReady = ref(false)
let searchTimer = null
const showCreateDrawer = ref(false)
const evalFormRef = ref()
const creating = ref(false)
const modelOptions = ref([])
const taskOptions = ref([])
const datasetOptions = ref([])
const createTaskId = ref(null)
const createCheckpointSteps = ref([])
const createBestCheckpointStep = ref(null)
let listPollTimer = null

function statusType(s) {
  return statusTagType(s)
}

function formatDate(s) {
  if (!s) return '-'
  return new Date(s).toLocaleString('zh-CN')
}

async function loadData(showLoading = true) {
  if (showLoading) loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize.value, sort_by: 'created_at', sort_order: 'desc' }
    if (statusFilter.value) params.status = statusFilter.value
    if (search.value) params.search = search.value
    const res = await evaluationsApi.list(params)
    items.value = res.items || []
    total.value = res.total || 0
    const hasRunning = (items.value || []).some((x) => x.status === 'running')
    if (hasRunning) startListPoll()
    else stopListPoll()
  } finally {
    if (showLoading) loading.value = false
  }
}

function startListPoll() {
  stopListPoll()
  listPollTimer = setInterval(() => {
    loadData(false)
  }, 2000)
}

function stopListPoll() {
  if (listPollTimer) {
    clearInterval(listPollTimer)
    listPollTimer = null
  }
}

async function loadOptions() {
  try {
    const [ds, models, tasks] = await Promise.all([
      datasetsApi.list({ page: 1, page_size: 500 }),
      modelsApi.listAll().catch(() => []),
      tasksApi.list({ page: 1, page_size: 200, status: 'completed' }).catch(() => ({ items: [] }))
    ])
    datasetOptions.value = ds.items || []
    modelOptions.value = Array.isArray(models) ? models : []
    taskOptions.value = tasks.items || []
  } catch {
    datasetOptions.value = []
    modelOptions.value = []
    taskOptions.value = []
  }
}

function openCreate() {
  createTaskId.value = null
  createCheckpointSteps.value = []
  createBestCheckpointStep.value = null
  loadOptions()
  showCreateDrawer.value = true
}

async function onTaskChangeForCreate(taskId) {
  if (!taskId) {
    createCheckpointSteps.value = []
    createBestCheckpointStep.value = null
    return
  }
  try {
    const r = await tasksApi.getCheckpoints(taskId)
    createCheckpointSteps.value = r.checkpoint_steps || []
    createBestCheckpointStep.value = r.best_checkpoint_step ?? null
  } catch {
    createCheckpointSteps.value = []
    createBestCheckpointStep.value = null
  }
}

function submitCreate() {
  evalFormRef.value?.validateAndSubmit()
}

async function onCreateSubmit(payload) {
  creating.value = true
  try {
    const res = await evaluationsApi.create(payload)
    ElMessage.success('评估已创建')
    showCreateDrawer.value = false
    loadData()
    router.push({ name: 'EvaluationDetail', params: { id: res.id } })
  } catch (e) {
    ElMessage.error(e?.response?.data?.message || e?.message || '创建失败')
  } finally {
    creating.value = false
  }
}

function openDetail(id) {
  router.push({ name: 'EvaluationDetail', params: { id } })
}

async function handleStop(row) {
  try {
    const res = await evaluationsApi.stop(row.id)
    ElMessage.success(res?.message || '评估已终止')
    loadData()
  } catch (e) {
    ElMessage.error(e?.response?.data?.message || e?.message || '操作失败')
  }
}

onMounted(async () => {
  await loadData()
  listReady.value = true
})
onUnmounted(() => {
  stopListPoll()
})

watch(statusFilter, () => {
  if (!listReady.value) return
  page.value = 1
  loadData()
})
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
.page-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px; }
.page-title { margin: 0; font-size: 20px; }
.pagination { margin-top: 16px; }
</style>
