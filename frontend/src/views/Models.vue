<template>
  <div class="models-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">微调模型</h2>
        <p class="page-desc">部署、推理与下载训练产物</p>
      </div>
    </div>
    <el-card>
      <div class="toolbar">
        <el-input
          v-model="search"
          placeholder="搜索模型名称、基础模型或 lineage"
          clearable
          style="width: 260px"
        />
        <el-select v-model="deployedFilter" placeholder="部署状态" clearable style="width: 120px">
          <el-option label="全部" value="" />
          <el-option label="已部署" value="true" />
          <el-option label="未部署" value="false" />
        </el-select>
        <el-button type="primary" link @click="showMoreFilters = !showMoreFilters">
          {{ showMoreFilters ? '收起筛选' : extraFilterItems.length ? `更多筛选 (${extraFilterItems.length})` : '更多筛选' }}
        </el-button>
        <el-button type="primary" link @click="showExtraCols = !showExtraCols">
          {{ showExtraCols ? '精简列' : '更多列' }}
        </el-button>
      </div>
      <div v-show="showMoreFilters" class="toolbar toolbar-more">
        <el-select v-model="creatorFilter" placeholder="创建人" clearable style="width: 120px">
          <el-option label="全部" :value="null" />
          <el-option v-for="u in creatorOptions" :key="u.id" :label="u.username" :value="u.id" />
        </el-select>
        <el-date-picker v-model="createdAtRange" type="daterange" range-separator="至" start-placeholder="创建时间起" end-placeholder="创建时间止" value-format="YYYY-MM-DD" clearable style="width: 240px" />
        <el-select v-model="sortBy" placeholder="排序字段" style="width: 140px">
          <el-option label="创建时间" value="created_at" />
          <el-option label="名称" value="name" />
          <el-option label="版本" value="version" />
          <el-option label="模型大小" value="size_gb" />
          <el-option label="部署状态" value="deployed" />
          <el-option label="根基础模型" value="root_base_name" />
        </el-select>
        <el-select v-model="sortOrder" placeholder="方向" style="width: 90px">
          <el-option label="倒序" value="desc" />
          <el-option label="正序" value="asc" />
        </el-select>
      </div>
      <ActiveFilterHint
        :visible="!showMoreFilters"
        :items="extraFilterItems"
        @remove="clearExtraFilter"
        @clear="clearExtraFilters"
      />
      <el-table v-loading="loading" :data="items" stripe @sort-change="onSortChange">
        <template #empty>
          <EmptyState type="model" />
        </template>
        <el-table-column v-if="showExtraCols" prop="id" label="ID" width="80" />
        <el-table-column prop="name" label="名称" min-width="160" sortable="custom" />
        <el-table-column v-if="showExtraCols" prop="root_base_name" label="根基础模型" width="140" sortable="custom" />
        <el-table-column prop="version" label="版本" width="90" sortable="custom" />
        <el-table-column prop="size_gb" label="大小" width="90" sortable="custom">
          <template #default="{ row }">{{ formatSizeGb(row.size_gb) }}</template>
        </el-table-column>
        <el-table-column prop="dataset_name" label="数据集" width="120">
          <template #default="{ row }">{{ row.dataset_name || '-' }}</template>
        </el-table-column>
        <el-table-column v-if="showExtraCols" prop="val_dataset_name" label="验证集" width="120">
          <template #default="{ row }">{{ row.val_dataset_name || '-' }}</template>
        </el-table-column>
        <el-table-column v-if="showExtraCols" prop="lineage" label="Lineage" min-width="220" show-overflow-tooltip />
        <el-table-column prop="deployed" label="部署" width="90" sortable="custom">
          <template #default="{ row }">
            <el-tag :type="row.deployed ? 'success' : 'info'">{{ row.deployed ? '已部署' : '未部署' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column v-if="showExtraCols" label="Endpoint" min-width="280">
          <template #default="{ row }">
            <div v-if="row.deployed && row.internal_endpoint" class="endpoint-stack">
              <span class="endpoint-label">内网</span>
              <span class="endpoint-text" :title="row.internal_endpoint">{{ row.internal_endpoint }}</span>
              <span class="endpoint-label public">外网</span>
              <span class="endpoint-text" :title="row.public_endpoint">{{ row.public_endpoint || '-' }}</span>
            </div>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column v-if="showExtraCols" label="来源任务" width="140">
          <template #default="{ row }">
            <router-link v-if="row.task_id" :to="{ path: '/tasks', query: { detail: row.task_id } }" class="task-link">
              {{ row.task_name || `#${row.task_id}` }}
            </router-link>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column label="GPU" width="160">
          <template #default="{ row }">
            <span v-if="!row.deployed">-</span>
            <span v-else>
              <span class="gpu-node">{{ row.deployed_node_name || '默认' }}</span>
              <span v-if="row.deployed_gpu_indexes && row.deployed_gpu_indexes.length">
                <el-tag v-for="i in row.deployed_gpu_indexes" :key="i" size="small" class="gpu-tag">GPU{{ i }}</el-tag>
              </span>
            </span>
          </template>
        </el-table-column>
        <el-table-column v-if="showExtraCols" label="推理测试结果" min-width="200">
          <template #default="{ row }">
            <div v-if="row.last_inference_result" class="last-inference">
              <div class="last-inference-content" :title="row.last_inference_result">{{ row.last_inference_result }}</div>
              <div class="last-inference-meta">{{ row.last_inference_at ? formatDate(row.last_inference_at) : '' }}</div>
            </div>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="170" sortable="custom">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column v-if="showExtraCols" prop="created_by_username" label="创建人" width="100">
          <template #default="{ row }">{{ row.created_by_username || '-' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <div class="op-btns">
              <el-button link type="primary" size="small" @click="openDetail(row.id)">查看</el-button>
              <el-button v-if="userStore.hasPermission('model:deploy') && !row.deployed" link type="success" size="small" :loading="deployingId === row.id" @click="handleDeploy(row)">部署</el-button>
              <el-button v-else-if="userStore.hasPermission('model:undeploy') && row.deployed" link type="warning" size="small" :loading="undeployingId === row.id" :disabled="undeployingId !== null" @click="handleUndeploy(row)">停止</el-button>
              <el-dropdown
                trigger="click"
                popper-class="model-more-dropdown"
                @visible-change="(v) => v && userStore.hasPermission('model:download') && loadModelFiles(row.id)"
              >
                <el-button link type="primary" size="small">更多</el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item v-if="userStore.hasPermission('model:inference') && row.deployed" @click="openInference(row)">推理测试</el-dropdown-item>
                    <template v-if="userStore.hasPermission('model:download')">
                      <el-dropdown-item v-if="modelFileErrors[row.id]" disabled>文件列表加载失败</el-dropdown-item>
                      <el-dropdown-item v-else-if="!modelFiles[row.id]?.length" disabled>暂无下载文件</el-dropdown-item>
                      <el-dropdown-item
                        v-else
                        :disabled="modelArchiveDownloadingId !== null"
                        @click="handleDownloadArchive(row)"
                      >
                        {{ modelArchiveDownloadingId === row.id ? '模型打包下载中...' : '下载模型（ZIP）' }}
                      </el-dropdown-item>
                    </template>
                    <el-dropdown-item v-if="userStore.hasPermission('model:inference') && row.deployed && row.internal_endpoint" @click="copyEndpoint(row, 'internal')">复制内网调用</el-dropdown-item>
                    <el-dropdown-item v-if="userStore.hasPermission('model:inference') && row.deployed && row.public_endpoint" @click="copyEndpoint(row, 'public')">复制外网调用</el-dropdown-item>
                    <el-dropdown-item v-if="userStore.hasPermission('model:delete')" divided @click="confirmDeleteById(row.id)">删除</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :total="total"
        :page-sizes="[10, 20, 50, 100, 200, 500]"
        layout="total, sizes, prev, pager, next"
        class="pagination"
        @change="loadData"
      />
    </el-card>

    <!-- 详情弹窗 -->
    <el-dialog v-model="showDetail" title="微调模型详情" width="640px" @opened="drawMetricsChart">
      <template v-if="detail">
        <el-descriptions :column="1" border class="detail-desc full-content" label-align="left" :label-width="100">
        <el-descriptions-item label="ID">{{ detail.id }}</el-descriptions-item>
        <el-descriptions-item label="名称">{{ detail.name }}</el-descriptions-item>
        <el-descriptions-item label="根基础模型">{{ detail.root_base_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="版本">{{ detail.version }}</el-descriptions-item>
        <el-descriptions-item label="模型大小">{{ formatSizeGb(detail.size_gb) }}</el-descriptions-item>
        <el-descriptions-item label="数据集">{{ detail.dataset_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="验证集">{{ detail.val_dataset_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="Lineage">{{ detail.lineage || '-' }}</el-descriptions-item>
        <el-descriptions-item label="部署状态">
          <el-tag :type="detail.deployed ? 'success' : 'info'">{{ detail.deployed ? '已部署' : '未部署' }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item v-if="detail.deployed" label="内网 Endpoint">
          <div class="endpoint-copy-row">
            <span class="endpoint-text">{{ detail.internal_endpoint || '-' }}</span>
            <el-button v-if="detail.internal_endpoint" link type="primary" @click="copyEndpoint(detail, 'internal')">复制完整调用</el-button>
          </div>
        </el-descriptions-item>
        <el-descriptions-item v-if="detail.deployed" label="外网 Endpoint">
          <div class="endpoint-copy-row">
            <span class="endpoint-text">{{ detail.public_endpoint || '-' }}</span>
            <el-button v-if="detail.public_endpoint" link type="primary" @click="copyEndpoint(detail, 'public')">复制完整调用</el-button>
          </div>
        </el-descriptions-item>
        <el-descriptions-item v-if="detail.deployed" label="模型 UID">{{ detail.serving_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="部署节点">{{ detail.deployed_node_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="占用资源 (GPU)">
          <span v-if="!detail.deployed">-</span>
          <span v-else-if="detail.deployed_gpu_indexes && detail.deployed_gpu_indexes.length">
            <el-tag v-for="i in detail.deployed_gpu_indexes" :key="i" size="small" class="gpu-tag">GPU{{ i }}</el-tag>
          </span>
          <span v-else>未指定 GPU</span>
        </el-descriptions-item>
        <el-descriptions-item label="显存(GB)">{{ detail.vram_gb != null ? detail.vram_gb : '-' }}</el-descriptions-item>
        <el-descriptions-item label="量化类型">{{ detail.quantization_type || '-' }}</el-descriptions-item>
        <el-descriptions-item label="硬件类型">{{ detail.hardware_type === 'ascend' ? '昇腾' : (detail.hardware_type || 'NVIDIA') }}</el-descriptions-item>
        <el-descriptions-item label="能力标签">{{ (detail.capability_tags && detail.capability_tags.length) ? detail.capability_tags.join(', ') : '-' }}</el-descriptions-item>
        <el-descriptions-item label="场景标签">{{ (detail.scenario_tags && detail.scenario_tags.length) ? detail.scenario_tags.join(', ') : '-' }}</el-descriptions-item>
        <el-descriptions-item label="提示词模板">{{ detail.prompt_template_name || '-' }}</el-descriptions-item>
        <el-descriptions-item v-if="detail.system_prompt" label="提示词" :span="2">
          <pre class="prompt-preview">{{ detail.system_prompt }}</pre>
        </el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ formatDate(detail.created_at) }}</el-descriptions-item>
        <el-descriptions-item label="创建人">{{ detail.created_by_username || '-' }}</el-descriptions-item>
        <el-descriptions-item v-if="detail.task_id" label="源训练任务">
          <router-link :to="{ path: '/tasks', query: { detail: detail.task_id } }" class="task-link">
            {{ detail.task_name || `训练任务 #${detail.task_id}` }}
          </router-link>
        </el-descriptions-item>
        <el-descriptions-item label="最近推理结果">
          <div v-if="detail.last_inference_result">
            <div v-if="detail.last_inference_prompt" class="last-inference-prompt">Prompt：{{ detail.last_inference_prompt }}</div>
            <div class="last-inference-content full">{{ detail.last_inference_result }}</div>
            <div class="last-inference-meta">{{ detail.last_inference_at ? formatDate(detail.last_inference_at) : '' }}</div>
          </div>
          <span v-else>暂无推理记录</span>
        </el-descriptions-item>
        </el-descriptions>
        <div v-if="detail.training_config && Object.keys(detail.training_config).length" class="detail-section">
          <h4>训练参数</h4>
          <el-descriptions :column="2" border size="small">
            <el-descriptions-item v-for="(val, key) in detail.training_config" :key="key" :label="formatTrainingParamLabel(key)">
              {{ formatTrainingParamValue(val) }}
            </el-descriptions-item>
          </el-descriptions>
        </div>
        <div v-if="(detail.loss_history && detail.loss_history.length) || (detail.mlflow_metrics && detail.mlflow_metrics.train_loss?.length)" class="detail-section">
          <h4>训练 Metrics（Loss 曲线）</h4>
          <div ref="metricsChartRef" class="chart" style="height: 220px"></div>
          <p v-if="detail.best_checkpoint_step || detail.early_stopped_at_step" class="chart-legend-hint">
            <span v-if="detail.best_checkpoint_step" class="hint-item">竖线「最佳 eval」：验证集指标最优步数 {{ detail.best_checkpoint_step }}</span>
            <span v-if="detail.early_stopped_at_step" class="hint-item">竖线「早停」：训练于步数 {{ detail.early_stopped_at_step }} 提前结束</span>
          </p>
        </div>
        <div v-if="(detail.checkpoint_steps?.length || detail.best_checkpoint_step) && detail.task_id" class="detail-section">
          <h4>保存的 Checkpoint</h4>
          <p class="checkpoint-desc">该模型对应训练任务中按 save_steps 保存的 checkpoint，可用于断点续训或选用其他步数。完整列表与日志见「来源任务」。</p>
          <div v-if="detail.checkpoint_steps?.length" class="checkpoint-tags">
            <el-tag
              v-for="s in detail.checkpoint_steps"
              :key="s"
              :type="s === detail.best_checkpoint_step ? 'success' : 'info'"
              size="small"
              class="checkpoint-tag"
            >
              Step {{ s }}{{ s === detail.best_checkpoint_step ? '（最佳 eval）' : '' }}
              <el-button
                v-if="userStore.hasPermission('task:view')"
                link
                type="primary"
                size="small"
                class="checkpoint-download-btn"
                :loading="checkpointDownloadKey === `${detail.task_id}:${s}`"
                :disabled="checkpointDownloadKey !== null"
                @click="downloadCheckpoint(detail.task_id, s)"
              >
                {{ checkpointDownloadKey === `${detail.task_id}:${s}` ? '下载中' : '下载' }}
              </el-button>
            </el-tag>
          </div>
          <p v-else class="checkpoint-empty">该任务未保存 checkpoint 或数据暂无。</p>
        </div>
        <div v-if="detail.mlflow_metrics && Object.keys(detail.mlflow_metrics).length" class="detail-section">
          <h4>MLflow Metrics 摘要</h4>
          <el-descriptions :column="2" border size="small">
            <el-descriptions-item v-if="detail.mlflow_metrics.train_loss?.length" label="训练步数">{{ detail.mlflow_metrics.steps?.length || detail.mlflow_metrics.train_loss?.length }}</el-descriptions-item>
            <el-descriptions-item v-if="detail.mlflow_metrics.train_loss?.length" label="最终 Train Loss">{{ detail.mlflow_metrics.train_loss?.slice(-1)[0] }}</el-descriptions-item>
            <el-descriptions-item v-if="detail.mlflow_metrics.eval_loss?.length" label="Eval 记录数">{{ detail.mlflow_metrics.eval_loss?.length }}</el-descriptions-item>
            <el-descriptions-item v-if="detail.path" label="模型路径">{{ detail.path }}</el-descriptions-item>
          </el-descriptions>
        </div>
      </template>
      <template #footer>
        <el-button v-if="userStore.hasPermission('model:edit')" type="primary" plain @click="openMetadataEdit(detail)">编辑元数据</el-button>
        <el-button v-if="userStore.hasPermission('model:evaluate')" type="primary" @click="openEvaluation(detail)">发起评估</el-button>
        <el-button v-if="userStore.hasPermission('model:inference') && detail?.deployed" type="primary" plain @click="openInference(detail)">推理测试</el-button>
        <el-button @click="showDetail = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- 推理测试弹窗 -->
    <el-dialog v-model="showInference" title="在线推理测试" width="560px" :close-on-click-modal="false">
      <template v-if="inferenceModel">
        <div class="inference-model-name">{{ inferenceModel.name }} {{ inferenceModel.version }}</div>
        <div v-if="inferenceTemplate" class="inference-template">
          已应用提示词模板：{{ inferenceTemplate }}
        </div>
        <el-input
          v-model="inferencePrompt"
          type="textarea"
          :rows="4"
          placeholder="输入 prompt 测试模型回复..."
          class="inference-prompt"
        />
        <div v-if="userStore.hasPermission('model:inference')" style="margin: 12px 0">
          <label>可选图片（PNG / JPEG / WebP，最大 5 MiB）
            <input type="file" accept="image/png,image/jpeg,image/webp" :disabled="inferenceLoading" @change="selectInferenceImage" />
          </label>
          <div v-if="inferenceImage" style="margin-top: 8px">
            <img :src="inferenceImage" :alt="inferenceImageName" style="max-width: 100%; max-height: 180px; object-fit: contain" />
            <el-button link :disabled="inferenceLoading" @click="inferenceImage = ''; inferenceImageName = ''">移除图片</el-button>
          </div>
        </div>
        <div v-if="inferenceResult" class="inference-result">
          <div class="inference-result-label">模型回复：</div>
          <div class="inference-result-content">{{ inferenceResult }}</div>
          <div v-if="inferenceRoutedNode" class="inference-routed-node">网关路由至节点：{{ inferenceRoutedNode }}</div>
        </div>
      </template>
      <template #footer>
        <el-button @click="showInference = false">关闭</el-button>
        <el-button type="primary" :loading="inferenceLoading" @click="runInference">
          发送
        </el-button>
      </template>
    </el-dialog>

    <!-- 部署弹窗：可选算力节点与具体 GPU -->
    <el-dialog v-model="showDeployDialog" title="部署模型" width="520px">
      <template v-if="deployTarget">
        <p class="deploy-target-name">{{ deployTarget.name }} {{ deployTarget.version }}</p>
        <el-form label-width="100px">
          <el-form-item label="算力节点">
            <el-select v-model="deployNodeId" placeholder="不指定则使用默认（网关按可用节点路由）" clearable style="width: 100%" @change="onDeployNodeChange">
              <el-option v-for="n in deployNodeOptions" :key="n.id" :label="`${n.name} (${n.vendor}, ${n.device_count}卡，已占${n.gpu_used || 0})`" :value="n.id" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="deployNodeId" label="指定 GPU">
            <div v-if="deployGpuLoading" class="gpu-loading">加载 GPU 占用中...</div>
            <div v-else>
              <el-checkbox-group v-model="deployGpuIndexes">
                <el-checkbox
                  v-for="g in deployNodeGpus"
                  :key="g.index"
                  :label="g.index"
                  :disabled="!deployGpuIndexes.includes(g.index) && (g.in_use || deployGpuIndexes.length >= 1)"
                >
                  {{ deployDeviceName }}{{ g.index }}<span v-if="g.in_use" class="gpu-used-hint">（{{ gpuOccupancyHint(g) }}）</span>
                  <span v-if="g.memory_total_mb" class="gpu-used-hint"> {{ gpuMemoryShort(g) }}</span>
                </el-checkbox>
              </el-checkbox-group>
              <div v-if="deployNodeGpus.length === 0" class="gpu-empty-hint">该节点暂无 GPU 数据</div>
              <div class="gpu-tip">未勾选时不锁定具体 GPU，由节点内部调度</div>
            </div>
          </el-form-item>
          <el-form-item label="提示词模板">
            <el-select v-model="deployPromptTemplateId" placeholder="选择部署时绑定的提示词模板" clearable filterable style="width: 100%">
              <el-option v-for="t in promptTemplateOptions" :key="t.id" :label="`${t.name} (${t.category_label})`" :value="t.id" />
            </el-select>
          </el-form-item>
        </el-form>
      </template>
      <template #footer>
        <el-button @click="showDeployDialog = false">取消</el-button>
        <el-button type="primary" :loading="deployingId === deployTarget?.id" @click="confirmDeploy">确定部署</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="showDeployResult" title="部署成功，复制调用信息" width="640px">
      <template v-if="deployResult">
        <el-alert type="success" :closable="false" show-icon title="内网与外网 Endpoint 均含地址、个人推理 Key、模型 UID 和示例 curl。" />
        <el-descriptions :column="1" border class="deploy-result-desc">
          <el-descriptions-item label="模型 UID">{{ deployResult.serving_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="内网 Endpoint">{{ deployResult.internal_endpoint || '-' }}</el-descriptions-item>
          <el-descriptions-item label="外网 Endpoint">{{ publicEndpointForBrowser(deployResult.public_endpoint) || '-' }}</el-descriptions-item>
        </el-descriptions>
        <div class="deploy-result-actions">
          <el-button type="primary" @click="copyEndpoint(deployResult, 'internal')">复制内网完整调用</el-button>
          <el-button type="primary" plain @click="copyEndpoint(deployResult, 'public')">复制外网完整调用</el-button>
        </div>
        <pre v-if="deployResult.public_call?.curl || deployResult.internal_call?.curl" class="deploy-curl-preview">{{ (deployResult.public_call && deployResult.public_call.curl) || deployResult.internal_call.curl }}</pre>
      </template>
      <template #footer>
        <el-button type="primary" @click="showDeployResult = false">完成</el-button>
      </template>
    </el-dialog>

    <!-- 编辑元数据弹窗 -->
    <el-dialog v-model="showMetadataForm" title="编辑模型元数据（调度标签）" width="480px" @close="resetMetadataForm">
      <el-form ref="metadataFormRef" :model="metadataForm" label-width="100px">
        <el-form-item label="显存(GB)">
          <el-input-number v-model="metadataForm.vram_gb" :min="0" clearable style="width: 100%" />
        </el-form-item>
        <el-form-item label="量化类型">
          <el-select v-model="metadataForm.quantization_type" clearable style="width: 100%">
            <el-option label="无" value="" />
            <el-option label="AWQ" value="awq" />
            <el-option label="GPTQ" value="gptq" />
          </el-select>
        </el-form-item>
        <el-form-item label="硬件类型">
          <el-select v-model="metadataForm.hardware_type" style="width: 100%">
            <el-option label="NVIDIA" value="nvidia" />
            <el-option label="昇腾" value="ascend" />
          </el-select>
        </el-form-item>
        <el-form-item label="能力标签">
          <el-select v-model="metadataForm.capability_tags" multiple collapse-tags placeholder="用于调度" style="width: 100%">
            <el-option v-for="c in capabilityOptions" :key="c.code" :label="c.name" :value="c.code" />
          </el-select>
        </el-form-item>
        <el-form-item label="场景标签">
          <el-select v-model="metadataForm.scenario_tags" multiple collapse-tags placeholder="用于调度" style="width: 100%">
            <el-option v-for="s in scenarioOptions" :key="s.code" :label="s.name" :value="s.code" />
          </el-select>
        </el-form-item>
        <el-form-item label="提示词模板">
          <el-select v-model="metadataForm.prompt_template_id" placeholder="选择绑定的提示词模板" clearable filterable style="width: 100%">
            <el-option v-for="t in promptTemplateOptions" :key="t.id" :label="`${t.name} (${t.category_label})`" :value="t.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showMetadataForm = false">取消</el-button>
        <el-button type="primary" :loading="metadataSubmitting" @click="submitMetadata">保存</el-button>
      </template>
    </el-dialog>
    <!-- 发起评估抽屉 -->
    <el-drawer v-model="showEvalDrawer" title="发起评估" size="520px" :close-on-click-modal="false">
      <EvaluationForm
        ref="evalFormRef"
        :initial-target="evalInitialTarget"
        :model-options="evalModelOptions"
        :task-options="[]"
        :dataset-options="evalDatasetOptions"
        :checkpoint-steps="[]"
        @submit="onEvalSubmit"
      />
      <template #footer>
        <el-button @click="showEvalDrawer = false">取消</el-button>
        <el-button type="primary" :loading="evalSubmitting" @click="evalFormRef?.validateAndSubmit()">确定</el-button>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, nextTick } from 'vue'
import * as echarts from 'echarts'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { useRouter, useRoute } from 'vue-router'
import { modelsApi, usersApi, tasksApi, datasetsApi, evaluationsApi, capabilitiesApi, scenariosApi, computeNodesApi, promptTemplatesApi } from '@/api'
import { buildApiUrl } from '@/utils/request'
import EmptyState from '@/components/EmptyState.vue'
import ActiveFilterHint from '@/components/ActiveFilterHint.vue'
import EvaluationForm from '@/components/EvaluationForm.vue'
import { formatSizeGb } from '@/utils/gpu'

const userStore = useUserStore()
const router = useRouter()
const route = useRoute()
const loading = ref(false)
const deployingId = ref(null)
const metricsChartRef = ref()
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const search = ref('')
const deployedFilter = ref('')
const modelFiles = ref({})
const modelFileErrors = ref({})
const modelArchiveDownloadingId = ref(null)
const checkpointDownloadKey = ref(null)
const creatorFilter = ref(null)
const creatorOptions = ref([])
const createdAtRange = ref(null)
const sortBy = ref('created_at')
const sortOrder = ref('desc')
const showMoreFilters = ref(false)
const showExtraCols = ref(false)
const listReady = ref(false)
let searchTimer = null

const MODEL_SORT_LABELS = {
  created_at: '创建时间',
  name: '名称',
  version: '版本',
  size_gb: '模型大小',
  deployed: '部署状态',
  root_base_name: '根基础模型'
}

const extraFilterItems = computed(() => {
  const items = []
  if (creatorFilter.value != null) {
    const user = creatorOptions.value.find((u) => u.id === creatorFilter.value)
    items.push({ key: 'creator', label: '创建人', text: user?.username || `#${creatorFilter.value}` })
  }
  if (createdAtRange.value?.length === 2) {
    items.push({ key: 'createdAt', label: '创建时间', text: `${createdAtRange.value[0]} 至 ${createdAtRange.value[1]}` })
  }
  if (sortBy.value !== 'created_at' || sortOrder.value !== 'desc') {
    items.push({
      key: 'sort',
      label: '排序',
      text: `${MODEL_SORT_LABELS[sortBy.value] || sortBy.value} ${sortOrder.value === 'asc' ? '正序' : '倒序'}`
    })
  }
  return items
})

function clearExtraFilter(key) {
  if (key === 'creator') creatorFilter.value = null
  else if (key === 'createdAt') createdAtRange.value = null
  else if (key === 'sort') {
    sortBy.value = 'created_at'
    sortOrder.value = 'desc'
  }
}

function clearExtraFilters() {
  creatorFilter.value = null
  createdAtRange.value = null
  sortBy.value = 'created_at'
  sortOrder.value = 'desc'
}

const showDetail = ref(false)
const detail = ref(null)
const deleting = ref(false)
const showInference = ref(false)
const inferenceModel = ref(null)
const inferencePrompt = ref('')
const inferenceImage = ref('')
const inferenceImageName = ref('')
const inferenceResult = ref('')
const inferenceRoutedNode = ref('')
const inferenceTemplate = ref('')
const inferenceLoading = ref(false)
const undeployingId = ref(null)
const showEvalDrawer = ref(false)
const evalFormRef = ref()
const evalInitialTarget = ref(null)
const evalModelOptions = ref([])
const evalDatasetOptions = ref([])
const evalSubmitting = ref(false)
const showMetadataForm = ref(false)
const metadataFormRef = ref()
const metadataForm = ref({ vram_gb: null, quantization_type: '', hardware_type: 'nvidia', capability_tags: [], scenario_tags: [], prompt_template_id: null })
const metadataSubmitting = ref(false)
const metadataModelId = ref(null)
const capabilityOptions = ref([])
const scenarioOptions = ref([])
const showDeployDialog = ref(false)
const showDeployResult = ref(false)
const deployResult = ref(null)
const deployTarget = ref(null)
const deployNodeId = ref(null)
const deployGpuIndexes = ref([])
const deployNodeGpus = ref([])
const deployGpuLoading = ref(false)
const deployPromptTemplateId = ref(null)
const computeNodeOptions = ref([])
const promptTemplateOptions = ref([])
const deployNodeOptions = computed(() => {
  const nodes = (computeNodeOptions.value || []).filter((node) => (node.device_count || 0) > 0)
  const vendor = deployTarget.value?.hardware_type || 'nvidia'
  const matched = nodes.filter((node) => (node.vendor || 'nvidia') === vendor)
  return matched.length ? matched : nodes
})
const deployDeviceName = computed(() => {
  const node = deployNodeOptions.value.find((item) => item.id === deployNodeId.value)
  const vendor = node?.vendor || deployTarget.value?.hardware_type
  return vendor === 'ascend' ? 'NPU' : 'GPU'
})

function formatDate(s) {
  if (!s) return '-'
  return new Date(s).toLocaleString('zh-CN')
}

function formatFileSize(bytes) {
  if (!bytes) return '0 B'
  const k = 1024
  const units = ['B', 'KB', 'MB', 'GB']
  const i = Math.min(3, Math.floor(Math.log(bytes) / Math.log(k)))
  return (bytes / Math.pow(k, i)).toFixed(2) + ' ' + units[i]
}

async function loadModelFiles(modelId) {
  modelFileErrors.value = { ...modelFileErrors.value, [modelId]: false }
  try {
    const res = await modelsApi.listFiles(modelId)
    modelFiles.value = { ...modelFiles.value, [modelId]: res.files || [] }
  } catch {
    modelFiles.value = { ...modelFiles.value, [modelId]: [] }
    modelFileErrors.value = { ...modelFileErrors.value, [modelId]: true }
  }
}

async function handleDownloadArchive(row) {
  modelArchiveDownloadingId.value = row.id
  try {
    const { ticket } = await modelsApi.createDownloadTicket(row.id)
    const a = document.createElement('a')
    a.href = buildApiUrl(`/models/${row.id}/download-browser`, { ticket })
    document.body.appendChild(a)
    a.click()
    a.remove()
    ElMessage.success('已交由浏览器下载，可在浏览器下载列表查看进度')
  } catch (e) {
    ElMessage.error(e?.response?.data?.message || '下载失败')
  } finally {
    modelArchiveDownloadingId.value = null
  }
}

async function downloadCheckpoint(taskId, step) {
  if (!taskId) return
  checkpointDownloadKey.value = `${taskId}:${step}`
  try {
    const { ticket } = await tasksApi.createCheckpointDownloadTicket(taskId, step)
    const a = document.createElement('a')
    a.href = buildApiUrl(`/tasks/${taskId}/checkpoint/${step}/download-browser`, { ticket })
    document.body.appendChild(a)
    a.click()
    a.remove()
    ElMessage.success(`checkpoint-${step}.zip 已交由浏览器下载`)
  } catch (e) {
    ElMessage.error(e?.response?.data?.message || e?.message || '下载失败')
  } finally {
    checkpointDownloadKey.value = null
  }
}

function handleQuery() {
  page.value = 1
  loadData()
}

function onSortChange({ prop, order }) {
  if (!prop) return
  sortBy.value = prop
  sortOrder.value = order === 'ascending' ? 'asc' : 'desc'
  page.value = 1
  loadData()
}

const TRAINING_PARAM_LABELS = {
  use_lora: '启用 LoRA',
  quantization_bits: '量化位数',
  learning_rate: '学习率',
  warmup_ratio: '预热比例',
  lr_scheduler_type: '学习率调度',
  per_device_train_batch_size: 'Batch Size',
  gradient_accumulation_steps: '梯度累积步数',
  num_train_epochs: '训练轮数',
  max_seq_length: '最大序列长度',
  train_split_ratio: '训练/验证集划分',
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
    const params = { page: page.value, page_size: pageSize.value, search: search.value, deployed: deployedFilter.value, sort_by: sortBy.value, sort_order: sortOrder.value }
    if (creatorFilter.value != null) params.created_by = creatorFilter.value
    if (createdAtRange.value && createdAtRange.value.length === 2) {
      params.created_at_start = createdAtRange.value[0]
      params.created_at_end = createdAtRange.value[1]
    }
    const res = await modelsApi.list(params)
    items.value = (res.items || []).map((item) => ({
      ...item,
      // The browser origin preserves a non-standard public port behind a tunnel/proxy.
      public_endpoint: publicEndpointForBrowser(item.public_endpoint),
    }))
    total.value = res.total
  } finally {
    loading.value = false
  }
}

async function openDetail(id) {
  const model = await modelsApi.get(id)
  detail.value = { ...model, public_endpoint: publicEndpointForBrowser(model.public_endpoint) }
  showDetail.value = true
}

function publicEndpointForBrowser(endpoint) {
  if (!endpoint || typeof window === 'undefined') return endpoint || ''
  try {
    const url = new URL(endpoint)
    url.protocol = window.location.protocol
    url.host = window.location.host
    return url.toString()
  } catch {
    return endpoint
  }
}

function openMetadataEdit(d) {
  if (!d?.id) return
  metadataModelId.value = d.id
  metadataForm.value = {
    vram_gb: d.vram_gb != null ? d.vram_gb : null,
    quantization_type: d.quantization_type || '',
    hardware_type: d.hardware_type || 'nvidia',
    capability_tags: Array.isArray(d.capability_tags) ? [...d.capability_tags] : [],
    scenario_tags: Array.isArray(d.scenario_tags) ? [...d.scenario_tags] : [],
    prompt_template_id: d.prompt_template_id || null,
  }
  showMetadataForm.value = true
}

function resetMetadataForm() {
  metadataModelId.value = null
  metadataForm.value = { vram_gb: null, quantization_type: '', hardware_type: 'nvidia', capability_tags: [], scenario_tags: [], prompt_template_id: null }
}

async function submitMetadata() {
  if (metadataModelId.value == null) return
  metadataSubmitting.value = true
  try {
    await modelsApi.updateMetadata(metadataModelId.value, metadataForm.value)
    ElMessage.success('元数据已更新')
    showMetadataForm.value = false
    if (detail.value?.id === metadataModelId.value) {
      detail.value = await modelsApi.get(metadataModelId.value)
    }
    loadData()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '更新失败')
  } finally {
    metadataSubmitting.value = false
  }
}

function openInference(row) {
  if (!row?.deployed) {
    ElMessage.warning('请先部署模型，再进行推理测试')
    return
  }
  inferenceModel.value = row
  inferencePrompt.value = ''
  inferenceImage.value = ''
  inferenceImageName.value = ''
  inferenceResult.value = ''
  inferenceRoutedNode.value = ''
  inferenceTemplate.value = row.prompt_template_name || ''
  showInference.value = true
}

async function openEvaluation(modelRow) {
  if (!modelRow?.id) return
  evalInitialTarget.value = { target_type: 'model', model_id: modelRow.id }
  evalModelOptions.value = [modelRow]
  try {
    const res = await datasetsApi.list({ page: 1, page_size: 500 })
    evalDatasetOptions.value = res.items || []
  } catch {
    evalDatasetOptions.value = []
  }
  showEvalDrawer.value = true
}

async function onEvalSubmit(payload) {
  evalSubmitting.value = true
  try {
    const res = await evaluationsApi.create(payload)
    ElMessage.success('评估已创建')
    showEvalDrawer.value = false
    router.push({ name: 'EvaluationDetail', params: { id: res.id } })
  } catch (e) {
    ElMessage.error(e?.response?.data?.message || e?.message || '创建失败')
  } finally {
    evalSubmitting.value = false
  }
}

async function selectInferenceImage(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 5 * 1024 * 1024) {
    ElMessage.warning('请选择不超过 5 MiB 的 PNG、JPEG 或 WebP 图片')
    return
  }
  try {
    const data = await new Promise((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(reader.result)
      reader.onerror = reject
      reader.readAsDataURL(file)
    })
    inferenceImage.value = String(data)
    inferenceImageName.value = file.name
  } catch {
    ElMessage.error('图片读取失败')
  }
}

async function runInference() {
  if (!inferenceModel.value || !inferencePrompt.value.trim()) {
    ElMessage.warning('请输入 prompt')
    return
  }
  inferenceLoading.value = true
  inferenceResult.value = ''
  inferenceRoutedNode.value = ''
  try {
    const res = await modelsApi.chat(inferenceModel.value.id, { prompt: inferencePrompt.value.trim(), image_data_url: inferenceImage.value || null })
    inferenceResult.value = res.content || '(无回复)'
    inferenceRoutedNode.value = res.routed_node_name || ''
    inferenceTemplate.value = res.applied_prompt_template || inferenceTemplate.value
    const modelId = inferenceModel.value.id
    const idx = items.value.findIndex((it) => it.id === modelId)
    if (idx >= 0) {
      items.value[idx] = {
        ...items.value[idx],
        last_inference_prompt: inferencePrompt.value.trim(),
        last_inference_result: res.content || '',
        last_inference_at: res.last_inference_at || new Date().toISOString()
      }
    }
    if (detail.value?.id === modelId) {
      detail.value = {
        ...detail.value,
        last_inference_prompt: inferencePrompt.value.trim(),
        last_inference_result: res.content || '',
        last_inference_at: res.last_inference_at || new Date().toISOString()
      }
    }
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.response?.data?.message || '推理失败')
  } finally {
    inferenceLoading.value = false
  }
}

function drawMetricsChart() {
  if (!metricsChartRef.value) return
  const d = detail.value
  const mm = d?.mlflow_metrics || {}
  const steps = mm.steps || (d?.loss_history?.length ? d.loss_history.map((_, i) => i + 1) : [])
  const trainLoss = mm.train_loss || d?.loss_history || []
  if (!steps.length || !trainLoss.length) return
  nextTick(() => {
    const chart = echarts.getInstanceByDom(metricsChartRef.value) || echarts.init(metricsChartRef.value)
    const series = [{ name: 'Train Loss', type: 'line', data: trainLoss, smooth: true }]
    if (mm.eval_loss?.length) {
      const evalMap = Object.fromEntries((mm.eval_loss || []).map((e) => [e.step, e.value]))
      const evalData = steps.map((s) => evalMap[s] ?? null)
      series.push({ name: 'Eval Loss', type: 'line', data: evalData, smooth: true })
    }
    const markLineData = []
    if (d?.best_checkpoint_step != null && steps.includes(d.best_checkpoint_step)) {
      markLineData.push({ name: '最佳 eval', xAxis: d.best_checkpoint_step, lineStyle: { color: '#67c23a', type: 'dashed' } })
    }
    if (d?.early_stopped_at_step != null && steps.includes(d.early_stopped_at_step)) {
      markLineData.push({ name: '早停', xAxis: d.early_stopped_at_step, lineStyle: { color: '#e6a23c', type: 'dashed' } })
    }
    const option = {
      legend: { data: series.map((s) => s.name) },
      xAxis: { type: 'category', data: steps, name: 'Step' },
      yAxis: { type: 'value', name: 'Loss' },
      series: series.map((s, i) => ({
        ...s,
        markLine: i === 0 && markLineData.length ? { data: markLineData, label: { show: true } } : undefined
      }))
    }
    chart.setOption(option, true)
  })
}

async function handleDeploy(row) {
  deployTarget.value = row
  deployNodeId.value = null
  deployGpuIndexes.value = []
  deployNodeGpus.value = []
  deployPromptTemplateId.value = row.prompt_template_id || null
  showDeployDialog.value = true
  if (deployNodeOptions.value.length === 1) {
    deployNodeId.value = deployNodeOptions.value[0].id
    await onDeployNodeChange()
  }
}

function gpuOccupancyHint(gpu) {
  const assignments = gpu?.assignments || []
  if (assignments.some((item) => item.type === 'process')) return '硬件占用中'
  if (assignments.some((item) => item.type === 'task')) return '训练占用中'
  if (assignments.some((item) => item.type === 'model')) return '部署占用中'
  return '占用中'
}

function gpuMemoryShort(gpu) {
  const total = Number(gpu?.memory_total_mb)
  const used = Number(gpu?.memory_used_mb)
  if (!Number.isFinite(total) || total <= 0) return ''
  const usedGb = (Number.isFinite(used) && used > 0 ? used : 0) / 1024
  return `${usedGb.toFixed(1)}/${(total / 1024).toFixed(0)}GB`
}

async function onDeployNodeChange() {
  deployGpuIndexes.value = []
  deployNodeGpus.value = []
  if (!deployNodeId.value) return
  deployGpuLoading.value = true
  try {
    const res = await computeNodesApi.getGpuUsage(deployNodeId.value)
    deployNodeGpus.value = res.gpus || []
  } catch (e) {
    deployNodeGpus.value = []
    ElMessage.warning('GPU 占用信息加载失败，可仍按节点级部署')
  } finally {
    deployGpuLoading.value = false
  }
}

async function confirmDeploy() {
  if (!deployTarget.value) return
  const selected = (deployGpuIndexes.value || []).map((v) => Number(v))
  const busy = (deployNodeGpus.value || []).filter((g) => g.in_use).map((g) => g.index)
  if (selected.length && selected.every((idx) => busy.includes(idx))) {
    ElMessage.error('所选 GPU 已被占用，请先停止该卡上的模型或改选空闲卡')
    return
  }
  if (deployNodeId.value && deployNodeGpus.value.length && !selected.length && deployNodeGpus.value.every((g) => g.in_use)) {
    ElMessage.error('该节点 GPU 均被占用，请先停止已部署模型后再部署')
    return
  }
  deployingId.value = deployTarget.value.id
  ElMessage.info('正在部署，请稍候…')
  try {
    const deployPayload = {}
    if (deployNodeId.value) deployPayload.node_id = deployNodeId.value
    if (deployGpuIndexes.value && deployGpuIndexes.value.length) {
      deployPayload.gpu_indexes = [...deployGpuIndexes.value].map((v) => Number(v))
    }
    if (deployPromptTemplateId.value) deployPayload.prompt_template_id = deployPromptTemplateId.value
    const res = await modelsApi.deploy(deployTarget.value.id, deployPayload)
    ElMessage.success('部署成功')
    showDeployDialog.value = false
    deployResult.value = {
      ...res,
      name: deployTarget.value.name,
      serving_name: res.serving_name || deployTarget.value.serving_name || deployTarget.value.name,
      inference_api_key: res.inference_api_key || '',
      public_endpoint: publicEndpointForBrowser(res.public_endpoint),
      public_call: res.public_call || {},
      internal_call: res.internal_call || {},
    }
    showDeployResult.value = true
    deployTarget.value = null
    deployNodeId.value = null
    deployGpuIndexes.value = []
    deployNodeGpus.value = []
    deployPromptTemplateId.value = null
    loadData()
  } catch {
    loadData()
  } finally {
    deployingId.value = null
  }
}

async function handleUndeploy(row) {
  if (undeployingId.value !== null) return
  undeployingId.value = row.id
  try {
    await modelsApi.undeploy(row.id)
    ElMessage.success('已停止部署')
    await loadData()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.response?.data?.message || '停止部署失败')
  } finally {
    undeployingId.value = null
  }
}

async function copyText(text) {
  if (!text) return false
  if (navigator?.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      return true
    } catch {
      // Fallback below for non-secure contexts or denied clipboard permission.
    }
  }
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', 'readonly')
  textarea.style.position = 'fixed'
  textarea.style.opacity = '0'
  textarea.style.pointerEvents = 'none'
  document.body.appendChild(textarea)
  textarea.focus()
  textarea.select()
  let copied = false
  try {
    copied = document.execCommand('copy')
  } catch {
    copied = false
  }
  document.body.removeChild(textarea)
  return copied
}

function buildInferenceCurl(row, network) {
  const packed = network === 'internal' ? row.internal_call : row.public_call
  let endpoint = packed?.endpoint || (network === 'internal' ? row.internal_endpoint : row.public_endpoint)
  if (network === 'public') endpoint = publicEndpointForBrowser(endpoint)
  const apiKey = row.inference_api_key || ''
  const model = packed?.model || row.serving_name || row.name
  if (!endpoint || !apiKey || !model) return ''
  const lines = [
    `# ${network === 'internal' ? '内网' : '外网'}推理调用`,
    `# Endpoint: ${endpoint}`,
    `# Authorization: Bearer ${apiKey}`,
    `# Model: ${model}`,
    `# Content-Type: application/json`,
  ]
  const body = JSON.stringify({ model, messages: [{ role: 'user', content: '你好' }] })
  const curl = packed?.curl && network === 'internal'
    ? packed.curl
    : `curl -X POST '${endpoint}' \\\n  -H 'Authorization: Bearer ${apiKey}' \\\n  -H 'Content-Type: application/json' \\\n  -d '${body}'`
  return `${lines.join('\n')}\n${curl}`
}

async function copyEndpoint(row, network) {
  const payload = { ...row }
  if (!payload.inference_api_key) {
    try {
      const ensured = await usersApi.ensureInferenceKey()
      payload.inference_api_key = ensured.key || ''
    } catch {
      payload.inference_api_key = ''
    }
  }
  const command = buildInferenceCurl(payload, network)
  if (!command) {
    ElMessage.error('推理调用信息不完整：需要 Endpoint、个人推理 API Key 和模型 UID。请到个人中心确认已生成密钥。')
    return
  }
  const copied = await copyText(command)
  const type = network === 'internal' ? '内网' : '外网'
  if (copied) {
    ElMessage.success(`${type}调用命令已复制，包含 Endpoint、Token 和模型名`)
    return
  }
  ElMessage.error('复制失败，请检查浏览器剪贴板权限')
}

function handleDelete(row) {
  deleteTarget.value = row
  showDelete.value = true
}

async function confirmDeleteById(id) {
  try {
    await ElMessageBox.confirm('确定要删除该微调模型吗？', '删除确认', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning'
    })
  } catch {
    return
  }
  deleting.value = true
  try {
    await modelsApi.delete(id)
    ElMessage.success('删除成功')
    loadData()
  } finally {
    deleting.value = false
  }
}

watch(
  () => [deployedFilter.value, creatorFilter.value, createdAtRange.value, sortBy.value, sortOrder.value],
  () => {
    if (!listReady.value) return
    page.value = 1
    loadData()
  }
)

watch(search, () => {
  if (!listReady.value) return
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    page.value = 1
    loadData()
  }, 300)
})

onMounted(async () => {
  try {
    creatorOptions.value = await usersApi.listOptions() || []
  } catch { creatorOptions.value = [] }
  try {
    capabilityOptions.value = await capabilitiesApi.listOptions() || []
  } catch { capabilityOptions.value = [] }
  try {
    scenarioOptions.value = await scenariosApi.listOptions() || []
  } catch { scenarioOptions.value = [] }
  try {
    computeNodeOptions.value = (await computeNodesApi.listOptions() || []).filter((node) => !/cloud|云/i.test(`${node.name || ''} ${node.host || ''}`))
  } catch { computeNodeOptions.value = [] }
  try {
    promptTemplateOptions.value = await promptTemplatesApi.listOptions() || []
  } catch { promptTemplateOptions.value = [] }
  if (route.query.deployed === 'true' || route.query.deployed === 'false') {
    deployedFilter.value = String(route.query.deployed)
  }
  await loadData()
  listReady.value = true
  if (route.query.detail) {
    openDetail(Number(route.query.detail))
  }
})
</script>

<style scoped>
.toolbar {
  margin-bottom: 12px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.toolbar-more {
  margin-bottom: 16px;
}
.models-page :deep(.el-table th.el-table__cell) { white-space: nowrap; }
.pagination { margin-top: 16px; justify-content: flex-end; }
.detail-desc { margin-bottom: 16px; }
.full-content :deep(.el-descriptions__content),
.full-content :deep(.el-descriptions__label) {
  word-break: break-word;
  overflow-wrap: break-word;
  white-space: normal;
}
.detail-section { margin-top: 20px; }
.detail-section h4 { margin: 0 0 12px; font-size: 14px; color: var(--text-secondary); }
.chart { min-height: 200px; }
.chart-legend-hint { margin-top: 8px; font-size: 12px; color: var(--el-text-color-secondary); }
.chart-legend-hint .hint-item { display: inline-block; margin-right: 16px; }
.task-link { color: var(--el-color-primary); text-decoration: none; }
.task-link:hover { text-decoration: underline; }
.checkpoint-desc { margin: 0 0 12px; font-size: 13px; color: var(--el-text-color-regular); }
.checkpoint-tags { display: flex; flex-wrap: wrap; gap: 8px; }
.checkpoint-tag { flex-shrink: 0; }
.checkpoint-download-btn { margin-left: 6px; vertical-align: middle; }
.checkpoint-empty { margin: 0; font-size: 13px; color: var(--el-text-color-secondary); }
:global(.model-more-dropdown) {
  max-width: min(520px, calc(100vw - 24px));
}
:global(.model-more-dropdown .el-dropdown-menu) {
  max-width: min(520px, calc(100vw - 24px));
  max-height: 60vh;
  overflow-x: hidden;
  overflow-y: auto;
}
:global(.model-more-dropdown .el-dropdown-menu__item) {
  min-width: 0;
  max-width: 100%;
}
.inference-model-name {
  font-size: 14px;
  color: var(--el-text-color-secondary);
  margin-bottom: 12px;
}
.inference-template {
  margin: -4px 0 12px;
  color: var(--el-color-success);
  font-size: 12px;
}
.inference-prompt { margin-bottom: 16px; }
.inference-result {
  margin-top: 16px;
  padding: 12px;
  background: var(--el-fill-color-light);
  border-radius: 6px;
}
.inference-result-label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 8px;
}
.inference-result-content {
  font-size: 14px;
  white-space: pre-wrap;
  word-break: break-word;
}
.inference-routed-node {
  margin-top: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.deploy-target-name {
  margin: 0 0 16px;
  font-weight: 500;
}
.prompt-preview {
  margin: 0;
  padding: 8px 10px;
  background: var(--el-fill-color-light);
  border-radius: 4px;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 12px;
  line-height: 1.5;
  max-height: 120px;
  overflow-y: auto;
}
.endpoint-copy-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.deploy-result-desc { margin-top: 12px; }
.deploy-result-actions { margin: 12px 0; display: flex; gap: 8px; flex-wrap: wrap; }
.deploy-curl-preview {
  margin: 0;
  padding: 12px;
  background: var(--el-fill-color-light);
  border-radius: 6px;
  font-size: 12px;
  white-space: pre-wrap;
  word-break: break-all;
}
.endpoint-stack {
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr);
  gap: 2px 8px;
  align-items: center;
}
.endpoint-label {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.endpoint-label.public {
  color: var(--el-color-success);
}
.gpu-node {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-right: 6px;
}
.gpu-tag {
  margin-right: 4px;
  margin-bottom: 2px;
}
.gpu-unspecified {
  font-size: 12px;
  color: var(--el-text-color-placeholder);
}
.last-inference {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.last-inference-content {
  font-size: 12px;
  color: var(--el-text-color-regular);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}
.last-inference-content.full {
  display: block;
  white-space: pre-wrap;
  padding: 8px 10px;
  background: var(--el-fill-color-light);
  border-radius: 4px;
  font-size: 13px;
  margin-top: 4px;
}
.last-inference-meta {
  font-size: 11px;
  color: var(--el-text-color-placeholder);
}
.last-inference-prompt {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.gpu-loading, .gpu-empty-hint, .gpu-tip {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.gpu-used-hint {
  margin-left: 4px;
  font-size: 12px;
  color: var(--el-color-warning);
}
.gpu-tip {
  margin-top: 6px;
}
</style>
