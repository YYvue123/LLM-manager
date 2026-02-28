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
        <el-table-column label="操作" width="280" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row.id)">查看</el-button>
            <el-button v-if="!row.deployed" link type="success" @click="handleDeploy(row)">一键部署</el-button>
            <el-button v-else link type="warning" @click="handleUndeploy(row)">停止部署</el-button>
            <el-button v-if="row.deployed && row.endpoint" link type="info" @click="copyEndpoint(row.endpoint)">复制 endpoint</el-button>
            <el-button link type="danger" @click="handleDelete(row)">删除</el-button>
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
    <el-dialog v-model="showDetail" title="微调模型详情" width="600px">
      <el-descriptions v-if="detail" :column="1" border>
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
      </el-descriptions>
    </el-dialog>

    <el-dialog v-model="showDelete" title="确认删除" width="400px">
      <p>确定要删除微调模型「{{ deleteTarget?.name }}」吗？</p>
      <template #footer>
        <el-button @click="showDelete = false">取消</el-button>
        <el-button type="danger" :loading="deleting" @click="confirmDelete">删除</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { modelsApi } from '@/api'

const loading = ref(false)
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const search = ref('')

const showDetail = ref(false)
const detail = ref(null)

const showDelete = ref(false)
const deleteTarget = ref(null)
const deleting = ref(false)

function formatDate(s) {
  if (!s) return '-'
  return new Date(s).toLocaleString('zh-CN')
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

async function handleDeploy(row) {
  try {
    const res = await modelsApi.deploy(row.id)
    ElMessage.success('部署成功')
    loadData()
    if (res.endpoint) copyEndpoint(res.endpoint)
  } catch (_) {}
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

async function confirmDelete() {
  if (!deleteTarget.value) return
  deleting.value = true
  try {
    await modelsApi.delete(deleteTarget.value.id)
    ElMessage.success('删除成功')
    showDelete.value = false
    loadData()
  } finally {
    deleting.value = false
  }
}

onMounted(loadData)
</script>

<style scoped>
.page-header { margin-bottom: 20px; }
.page-title { margin: 0; color: #303133; }
.toolbar { margin-bottom: 16px; }
.pagination { margin-top: 16px; justify-content: flex-end; }
</style>
