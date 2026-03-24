<template>
  <div v-if="url" class="eval-media-block">
    <span class="lbl">{{ label }}</span>
    <code class="url-code">{{ url }}</code>

    <div v-if="kind === 'image' && showImage" class="img-wrap">
      <el-image
        :src="displaySrc"
        :preview-src-list="previewList"
        fit="contain"
        class="thumb thumb-click"
        preview-teleported
        hide-on-click-modal
      />
      <span class="media-hint">点击图片可放大预览</span>
    </div>

    <div v-else-if="kind === 'video' && displaySrc" class="av-wrap av-wrap--video">
      <video
        ref="inlineVideoRef"
        :src="displaySrc"
        controls
        class="media-ctrl media-video-inline"
        playsinline
        @click.stop
      />
      <div class="av-actions">
        <el-button type="primary" link size="small" @click="openDialog">放大播放</el-button>
      </div>
    </div>

    <div v-else-if="kind === 'audio' && displaySrc" class="av-wrap av-wrap--audio">
      <div class="audio-shell">
        <audio ref="inlineAudioRef" :src="displaySrc" controls class="media-ctrl media-audio" @click.stop />
      </div>
      <div class="av-actions">
        <el-button type="primary" link size="small" @click="openDialog">弹出播放</el-button>
      </div>
    </div>

    <el-tag v-if="loadError" type="warning" size="small">媒体加载失败（权限或文件不存在）</el-tag>
    <el-tag v-else-if="!canEmbed" type="info" size="small">无法内嵌预览（如 s3:// 需换为可访问 URL）</el-tag>

    <el-dialog
      v-model="dialogVisible"
      :title="`${label} · 播放`"
      width="85%"
      destroy-on-close
      append-to-body
      @closed="onDialogClosed"
    >
      <video v-if="kind === 'video'" ref="dlgVideoRef" :src="displaySrc" controls class="dlg-video" playsinline />
      <audio v-else-if="kind === 'audio'" ref="dlgAudioRef" :src="displaySrc" controls class="dlg-audio" />
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, watch, onUnmounted } from 'vue'
import { useUserStore } from '@/stores/user'
import { datasetsApi } from '@/api'

const props = defineProps({
  label: { type: String, default: '' },
  url: { type: [String, null], default: null },
  datasetId: { type: [Number, null], default: null },
  kind: { type: String, default: 'image' }
})

const userStore = useUserStore()
const blobUrl = ref('')
const loadError = ref(false)
const dialogVisible = ref(false)
const inlineVideoRef = ref(null)
const inlineAudioRef = ref(null)
const dlgVideoRef = ref(null)
const dlgAudioRef = ref(null)

const resolved = computed(() => {
  const u = props.url
  if (!u || typeof u !== 'string') return ''
  if (u.startsWith('http://') || u.startsWith('https://')) return u
  if (u.startsWith('/api/')) return u
  if (props.datasetId != null && !u.startsWith('s3://')) return datasetsApi.mediaUrl(props.datasetId, u)
  return u
})

const needsFetch = computed(
  () => !!resolved.value && resolved.value.startsWith('/api/')
)

const canEmbed = computed(
  () =>
    !!resolved.value &&
    (resolved.value.startsWith('http') ||
      resolved.value.startsWith('/api/'))
)

const displaySrc = computed(() => {
  if (!canEmbed.value) return ''
  if (needsFetch.value) return blobUrl.value || ''
  return resolved.value
})

const showImage = computed(() => props.kind === 'image' && !!displaySrc.value)

const previewList = computed(() => (displaySrc.value ? [displaySrc.value] : []))

function revokeBlob() {
  if (blobUrl.value) {
    URL.revokeObjectURL(blobUrl.value)
    blobUrl.value = ''
  }
}

async function loadProtectedMedia(path) {
  loadError.value = false
  const abs =
    typeof window !== 'undefined' && path.startsWith('/')
      ? `${window.location.origin}${path}`
      : path
  try {
    const headers = {}
    if (userStore.token) headers.Authorization = `Bearer ${userStore.token}`
    const res = await fetch(abs, { headers })
    if (!res.ok) {
      loadError.value = true
      return
    }
    const blob = await res.blob()
    blobUrl.value = URL.createObjectURL(blob)
  } catch {
    loadError.value = true
  }
}

watch(
  () => resolved.value,
  async (path) => {
    revokeBlob()
    loadError.value = false
    if (!path || !path.startsWith('/api/')) return
    await loadProtectedMedia(path)
  },
  { immediate: true }
)

function openDialog() {
  dialogVisible.value = true
}

function onDialogClosed() {
  dlgVideoRef.value?.pause?.()
  dlgAudioRef.value?.pause?.()
}

onUnmounted(() => {
  revokeBlob()
})
</script>

<style scoped>
.eval-media-block {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
}
.lbl {
  font-weight: 600;
  font-size: 13px;
}
.url-code {
  font-size: 11px;
  word-break: break-all;
  color: var(--el-text-color-secondary);
}
.img-wrap {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
}
.thumb {
  max-width: 280px;
  max-height: 200px;
  border-radius: 6px;
}
.thumb-click {
  cursor: zoom-in;
}
.media-hint {
  font-size: 11px;
  color: var(--el-text-color-secondary);
}
.av-wrap {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  max-width: 100%;
  min-width: 0;
  box-sizing: border-box;
}
.av-wrap--video {
  width: 100%;
}
.av-wrap--audio {
  width: 100%;
}
.audio-shell {
  width: 100%;
  max-width: 100%;
  min-width: 0;
  overflow: hidden;
  box-sizing: border-box;
}
.media-ctrl {
  max-width: 100%;
  border-radius: 6px;
  background: #000;
}
/* 内嵌视频固定最大尺寸，避免随源分辨率撑破布局 */
.media-video-inline {
  width: 100%;
  max-width: 420px;
  max-height: 236px;
  height: auto;
  object-fit: contain;
  vertical-align: middle;
  background: #000;
}
.media-audio {
  display: block;
  width: 100%;
  max-width: 100%;
  min-width: 0;
  background: transparent;
}
.av-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.dlg-video {
  width: 100%;
  max-height: 70vh;
  border-radius: 6px;
  background: #000;
}
.dlg-audio {
  width: 100%;
  margin-top: 8px;
}
</style>
