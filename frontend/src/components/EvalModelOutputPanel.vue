<template>
  <div class="output-panel">
    <pre class="out-pre">{{ textPart }}</pre>
    <EvalMediaBlock label="输出图像" :url="body?.image" :dataset-id="datasetId" kind="image" />
    <EvalMediaBlock label="输出音频" :url="body?.audio" :dataset-id="datasetId" kind="audio" />
    <EvalMediaBlock label="输出视频" :url="body?.video" :dataset-id="datasetId" kind="video" />
    <div v-if="out?.metrics && Object.keys(out.metrics).length" class="metrics">
      <el-tag v-for="(v, k) in out.metrics" :key="k" size="small" class="mr4">{{ k }}: {{ fmtNum(v) }}</el-tag>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import EvalMediaBlock from '@/components/EvalMediaBlock.vue'

const props = defineProps({
  out: { type: Object, default: null },
  datasetId: { type: [Number, null], default: null }
})

const body = computed(() => props.out?.output || {})

const textPart = computed(() => {
  const b = body.value
  if (typeof b.text === 'string') return b.text || '—'
  if (b && typeof b === 'object' && Object.keys(b).length) return JSON.stringify(b, null, 2)
  return '—'
})

function fmtNum(v) {
  if (v == null) return '—'
  if (typeof v === 'number' && !Number.isInteger(v)) return v.toFixed(3)
  return String(v)
}
</script>

<style scoped>
.output-panel {
  min-height: 40px;
}
.out-pre {
  white-space: pre-wrap;
  font-family: inherit;
  font-size: 13px;
  line-height: 1.5;
  margin: 0 0 8px;
  padding: 8px;
  background: var(--el-fill-color-light);
  border-radius: 6px;
  min-height: 72px;
}
.metrics {
  margin-top: 8px;
}
.mr4 {
  margin-right: 4px;
}
</style>
