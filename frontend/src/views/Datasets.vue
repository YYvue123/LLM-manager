<template>
  <div class="datasets-page">
    <div class="page-header">
      <h2 class="page-title">数据集管理</h2>
      <el-button v-if="userStore.hasPermission('dataset:create')" type="primary" @click="showUpload = true">
        <el-icon><Upload /></el-icon>
        上传数据集
      </el-button>
    </div>
    <el-card>
      <div class="toolbar">
        <el-input
          v-model="search"
          placeholder="搜索数据集名称或描述"
          clearable
          style="width: 260px"
          @input="loadData"
        />
      </div>
      <el-table v-loading="loading" :data="items" stripe>
        <template #empty>
          <el-empty description="暂无数据集" />
        </template>
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="name" label="名称" min-width="180" />
        <el-table-column prop="file_size" label="文件大小" width="120">
          <template #default="{ row }">{{ formatSize(row.file_size) }}</template>
        </el-table-column>
        <el-table-column prop="version" label="版本" width="100" />
        <el-table-column prop="sample_count" label="样本数" width="100" />
        <el-table-column prop="created_by_username" label="创建人" width="100">
          <template #default="{ row }">{{ row.created_by_username || '-' }}</template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="180">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row.id)">查看</el-button>
            <el-button v-if="userStore.hasPermission('dataset:view')" link type="success" @click="handleDownload(row)">下载</el-button>
            <el-popconfirm
              v-if="userStore.hasPermission('dataset:delete')"
              title="确定要删除该数据集吗？"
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

    <!-- 上传弹窗 -->
    <el-dialog v-model="showUpload" title="上传数据集" width="500px" @close="resetUpload">
      <el-form ref="uploadFormRef" :model="uploadForm" :rules="uploadRules" label-width="80px">
        <el-form-item label="名称" prop="name">
          <el-input v-model="uploadForm.name" placeholder="可选，默认使用文件名" />
        </el-form-item>
        <el-form-item label="描述" prop="description">
          <el-input v-model="uploadForm.description" type="textarea" rows="2" placeholder="可选" />
        </el-form-item>
        <el-form-item label="文件" required>
          <el-upload
            ref="uploadRef"
            :auto-upload="false"
            :limit="1"
            :on-change="onFileChange"
            accept=".jsonl,.json,.csv,.txt"
          >
            <el-button type="primary">选择文件</el-button>
          </el-upload>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showUpload = false">取消</el-button>
        <el-button type="primary" :loading="uploading" @click="submitUpload">上传</el-button>
      </template>
    </el-dialog>

    <!-- 详情弹窗 -->
    <el-dialog v-model="showDetail" title="数据集详情" width="560px">
      <el-descriptions v-if="detail" :column="1" border>
        <el-descriptions-item label="ID">{{ detail.id }}</el-descriptions-item>
        <el-descriptions-item label="名称">{{ detail.name }}</el-descriptions-item>
        <el-descriptions-item label="描述">{{ detail.description || '-' }}</el-descriptions-item>
        <el-descriptions-item label="文件大小">{{ formatSize(detail.file_size) }}</el-descriptions-item>
        <el-descriptions-item label="版本">{{ detail.version }}</el-descriptions-item>
        <el-descriptions-item label="样本数">{{ detail.sample_count }}</el-descriptions-item>
        <el-descriptions-item label="创建人">{{ detail.created_by_username || '-' }}</el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ formatDate(detail.created_at) }}</el-descriptions-item>
      </el-descriptions>
    </el-dialog>

  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { datasetsApi } from '@/api'

const userStore = useUserStore()
const loading = ref(false)
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const search = ref('')

const showUpload = ref(false)
const uploadRef = ref()
const uploadFormRef = ref()
const uploadForm = reactive({ name: '', description: '' })
const uploadRules = {}
const uploadFile = ref(null)
const uploading = ref(false)

const showDetail = ref(false)
const detail = ref(null)
const deleting = ref(false)

function formatSize(bytes) {
  if (!bytes) return '0 B'
  const k = 1024
  const units = ['B', 'KB', 'MB', 'GB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return (bytes / Math.pow(k, i)).toFixed(2) + ' ' + units[i]
}

function formatDate(s) {
  if (!s) return '-'
  return new Date(s).toLocaleString('zh-CN')
}

function onFileChange(file) {
  uploadFile.value = file.raw
}

function resetUpload() {
  uploadForm.name = ''
  uploadForm.description = ''
  uploadFile.value = null
  uploadRef.value?.clearFiles()
}

async function loadData() {
  loading.value = true
  try {
    const res = await datasetsApi.list({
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

async function submitUpload() {
  if (!uploadFile.value) {
    ElMessage.warning('请选择文件')
    return
  }
  uploading.value = true
  try {
    await datasetsApi.upload(uploadFile.value, uploadForm.name, uploadForm.description)
    ElMessage.success('上传成功')
    showUpload.value = false
    loadData()
  } finally {
    uploading.value = false
  }
}

async function openDetail(id) {
  detail.value = await datasetsApi.get(id)
  showDetail.value = true
}

async function handleDownload(row) {
  try {
    const blob = await datasetsApi.download(row.id)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = (row.name || 'dataset') + (row.name?.match(/\.[^.]+$/) ? '' : '.jsonl')
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success('下载已开始')
  } catch (e) {
    ElMessage.error('下载失败')
  }
}

async function confirmDeleteById(id) {
  deleting.value = true
  try {
    await datasetsApi.delete(id)
    ElMessage.success('删除成功')
    loadData()
  } finally {
    deleting.value = false
  }
}

onMounted(loadData)
</script>

<style scoped>
.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}
.page-title {
  margin: 0;
  color: #303133;
}
.toolbar {
  margin-bottom: 16px;
}
.pagination {
  margin-top: 16px;
  justify-content: flex-end;
}
</style>
