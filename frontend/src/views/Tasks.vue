<template>
  <div class="tasks-page">
    <div v-if="!showCreate">
    <div class="page-header">
      <div>
        <h2 class="page-title">训练任务</h2>
        <p class="page-desc">创建、跟踪与复用微调任务</p>
      </div>
      <el-button v-if="userStore.hasPermission('task:create')" type="primary" @click="openCreate">
        <el-icon><Plus /></el-icon>
        创建任务
      </el-button>
    </div>
    <el-card>
      <div class="toolbar">
        <el-input
          v-model="search"
          placeholder="搜索任务名称或训练源"
          clearable
          style="width: 220px"
        />
        <el-select v-model="statusFilter" placeholder="状态" clearable style="width: 140px">
          <el-option label="全部状态" value="" />
          <el-option label="进行中" value="active" />
          <el-option label="待执行" value="pending" />
          <el-option label="运行中" value="running" />
          <el-option label="准备中" value="preparing" />
          <el-option label="保存与校验中" value="finalizing" />
          <el-option label="停止中" value="stopping" />
          <el-option label="已取消" value="cancelled" />
          <el-option label="已完成" value="completed" />
          <el-option label="失败" value="failed" />
        </el-select>
        <el-button type="primary" link @click="showMoreFilters = !showMoreFilters">
          {{ showMoreFilters ? '收起筛选' : extraFilterItems.length ? `更多筛选 (${extraFilterItems.length})` : '更多筛选' }}
        </el-button>
        <el-button type="primary" link @click="showExtraCols = !showExtraCols">
          {{ showExtraCols ? '精简列' : '更多列' }}
        </el-button>
      </div>
      <div v-show="showMoreFilters" class="toolbar toolbar-more">
        <el-select v-model="gpuFilter" placeholder="GPU 数量" clearable style="width: 110px">
          <el-option label="全部" value="" />
          <el-option v-for="n in 8" :key="n" :label="`${n} 卡`" :value="n" />
        </el-select>
        <el-select v-model="experimentFilter" placeholder="实验分组" clearable style="width: 130px">
          <el-option label="全部" :value="null" />
          <el-option v-for="e in experimentOptions" :key="e.id" :label="e.name" :value="e.id" />
        </el-select>
        <el-select v-model="creatorFilter" placeholder="创建人" clearable style="width: 120px">
          <el-option label="全部" :value="null" />
          <el-option v-for="u in creatorOptions" :key="u.id" :label="u.username" :value="u.id" />
        </el-select>
        <el-date-picker v-model="createdAtRange" type="daterange" range-separator="至" start-placeholder="创建时间起" end-placeholder="创建时间止" value-format="YYYY-MM-DD" clearable style="width: 240px" />
        <el-select v-model="sortBy" placeholder="排序" style="width: 130px">
          <el-option label="创建时间" value="created_at" />
          <el-option label="名称" value="name" />
          <el-option label="状态" value="status" />
          <el-option label="GPU 数量" value="gpu_count" />
          <el-option label="进度" value="progress" />
          <el-option label="ID" value="id" />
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
          <EmptyState type="task" action-text="创建任务" :show-action="userStore.hasPermission('task:create')" @action="openCreate" />
        </template>
        <el-table-column v-if="showExtraCols" prop="id" label="ID" width="80" sortable="custom" />
        <el-table-column prop="name" label="名称" min-width="160" sortable="custom" />
        <el-table-column v-if="showExtraCols" prop="source_name" label="训练源" width="160">
          <template #default="{ row }">{{ row.source_name || '-' }}</template>
        </el-table-column>
        <el-table-column prop="dataset_name" label="数据集" width="120">
          <template #default="{ row }">{{ row.dataset_name || '-' }}</template>
        </el-table-column>
        <el-table-column v-if="showExtraCols" prop="val_dataset_name" label="验证集" width="120">
          <template #default="{ row }">{{ row.val_dataset_name || '-' }}</template>
        </el-table-column>
        <el-table-column v-if="showExtraCols" prop="experiment_name" label="实验" width="100">
          <template #default="{ row }">{{ row.experiment_name || '-' }}</template>
        </el-table-column>
        <el-table-column prop="gpu_count" label="GPU" width="80" sortable="custom" />
        <el-table-column v-if="showExtraCols" prop="assigned_node_name" label="分配节点" width="120">
          <template #default="{ row }">{{ row.assigned_node_name || '-' }}</template>
        </el-table-column>
        <el-table-column v-if="showExtraCols" label="分配 GPU" width="160">
          <template #default="{ row }">
            <span v-if="row.assigned_gpu_indexes && row.assigned_gpu_indexes.length">
              <el-tag v-for="i in row.assigned_gpu_indexes" :key="i" size="small" class="gpu-tag">GPU{{ i }}</el-tag>
            </span>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="130" sortable="custom">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)">{{ taskStatusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="progress" label="进度" width="140" sortable="custom">
          <template #default="{ row }">
            <el-progress :percentage="Math.round(row.progress)" :status="['failed', 'cancelled'].includes(row.status) ? 'exception' : undefined" />
          </template>
        </el-table-column>
        <el-table-column v-if="showExtraCols" label="推理模型" width="140">
          <template #default="{ row }">
            <span v-if="row.export?.model_id">模型 #{{ row.export.model_id }}</span>
            <span v-else-if="row.export">{{ exportStatusLabel(row.export.status) }}</span>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column v-if="showExtraCols" prop="training_duration_display" label="训练时长" width="110">
          <template #default="{ row }">{{ row.training_duration_display || '-' }}</template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="170" sortable="custom">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </el-table-column>
        <el-table-column v-if="showExtraCols" prop="created_by_username" label="创建人" width="100">
          <template #default="{ row }">{{ row.created_by_username || '-' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="168" fixed="right">
          <template #default="{ row }">
            <div class="op-btns">
              <el-button link type="primary" size="small" @click="openDetail(row.id)">查看</el-button>
              <el-button v-if="userStore.hasPermission('task:stop') && (row.status === 'running' || (row.training_backend === 'tinyllava' && ['pending', 'preparing', 'finalizing'].includes(row.status)))" link type="warning" size="small" @click="handleStop(row)">停止</el-button>
              <el-dropdown trigger="click">
                <el-button link type="primary" size="small">更多</el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item @click="openCommandDialog(row)">查看命令</el-dropdown-item>
                    <el-dropdown-item v-if="userStore.hasPermission('task:create')" @click="handleCopy(row)">复制</el-dropdown-item>
                    <el-dropdown-item v-if="userStore.hasPermission('task:create') && ['failed', 'cancelled'].includes(row.status)" @click="handleRetry(row)">重试</el-dropdown-item>
                    <el-dropdown-item
                      v-if="userStore.hasPermission('task:delete') && row.training_backend !== 'tinyllava' && ['pending','failed'].includes(row.status)"
                      divided
                      @click="handleDelete(row)"
                    >删除</el-dropdown-item>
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
    </div>

    <!-- 创建任务向导 -->
    <div v-else class="create-wizard">
      <div class="page-header">
        <div>
          <h2 class="page-title">创建训练任务</h2>
          <p class="page-desc">分步填写资源与超参，确认后再提交</p>
        </div>
        <el-button @click="cancelCreate">返回列表</el-button>
      </div>
      <el-card>
        <el-steps :active="createStep" finish-status="success" align-center class="wizard-steps">
          <el-step title="资源与占卡" />
          <el-step title="训练超参" />
          <el-step title="确认提交" />
        </el-steps>
        <el-form ref="createFormRef" :model="createForm" :rules="createRules" label-width="120px" class="wizard-form">
          <div v-show="createStep === 0">
        <el-divider content-position="left">基本配置</el-divider>
        <el-form-item label="任务名称" prop="name">
          <el-input v-model="createForm.name" placeholder="请输入任务名称" />
        </el-form-item>
        <el-alert v-if="trainingBackend === 'tinyllava'" title="TinyLLaVA Factory：按模型架构接入，支持图文 ZIP 与纯文本监督数据。训练完成后自动导出，验证通过后可部署。" type="info" :closable="false" show-icon />
        <el-form-item label="训练源" prop="source_type">
          <el-radio-group v-model="createForm.source_type" @change="onSourceTypeChange">
            <el-radio label="base">基础模型</el-radio>
            <el-radio label="finetuned">微调模型（继续微调）</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="createForm.source_type === 'base'" label="选择基础模型" prop="source_id">
          <el-select v-model="createForm.source_id" placeholder="选择基础模型" style="width: 100%">
            <el-option v-for="m in baseModels" :key="m.id" :label="`${m.name} (${m.version})`" :value="m.id" />
          </el-select>
        </el-form-item>
        <el-form-item v-else label="选择微调模型" prop="source_id">
          <el-select v-model="createForm.source_id" placeholder="选择微调模型" style="width: 100%">
            <el-option v-for="m in finetunedModels" :key="m.id" :label="`${m.name} ${m.version}`" :value="m.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="数据集" prop="dataset_id">
          <el-select v-model="createForm.dataset_id" placeholder="选择数据集" style="width: 100%">
            <el-option v-for="d in datasets" :key="d.id" :label="d.name" :value="d.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="实验分组">
          <el-select v-model="createForm.experiment_id" placeholder="不指定" clearable style="width: 100%">
            <el-option v-for="e in experimentOptions" :key="e.id" :label="e.name" :value="e.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="验证集">
          <template #label>
            <span>验证集</span>
            <el-tooltip content="按文件指定验证集，不选则使用下方训练/验证划分比例" placement="top">
              <el-icon class="label-tip"><QuestionFilled /></el-icon>
            </el-tooltip>
          </template>
          <el-select v-model="createForm.val_dataset_id" placeholder="不指定验证集" clearable style="width: 100%">
            <el-option v-for="d in datasets" :key="d.id" :label="d.name" :value="d.id" :disabled="d.id === createForm.dataset_id" />
          </el-select>
        </el-form-item>
        <el-form-item label="GPU 数量" prop="gpu_count">
          <el-input-number v-model="createForm.gpu_count" :min="1" :max="trainingBackend === 'tinyllava' ? 2 : 8" @change="onGpuCountChange" />
        </el-form-item>
        <el-form-item label="算力节点">
          <el-select v-model="createForm.assigned_node_id" placeholder="不指定则自动分配" clearable style="width: 100%" @change="onAssignedNodeChange">
            <el-option v-for="n in matchingComputeNodes" :key="n.id" :label="`${n.name} (${n.vendor}, ${n.device_count}卡，已占${n.gpu_used || 0})`" :value="n.id" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="createForm.assigned_node_id" label="指定 GPU">
          <div v-if="assignedGpuLoading" class="gpu-loading">加载 GPU 占用中...</div>
          <div v-else>
            <el-checkbox-group v-model="createForm.assigned_gpu_indexes">
              <el-checkbox
                v-for="g in assignedNodeGpus"
                :key="g.index"
                :label="g.index"
                :disabled="(g.in_use && !createForm.assigned_gpu_indexes.includes(g.index)) || (createForm.assigned_gpu_indexes.length >= createForm.gpu_count && !createForm.assigned_gpu_indexes.includes(g.index))"
              >
                {{ sourceVendor === 'ascend' ? 'NPU' : 'GPU' }}{{ g.index }}<span v-if="g.in_use" class="gpu-used-hint">（{{ gpuOccupancyHint(g) }}）</span>
              </el-checkbox>
            </el-checkbox-group>
            <div v-if="assignedNodeGpus.length === 0" class="gpu-empty-hint">该节点暂无 GPU 数据</div>
            <div class="gpu-tip">需勾选 {{ createForm.gpu_count }} 张 GPU；不勾选则由节点内部调度</div>
          </div>
        </el-form-item>
          </div>

          <div v-show="createStep === 1">
        <el-divider content-position="left">训练超参数</el-divider>
        <div class="preset-row">
          <span class="preset-label">预设配置：</span>
          <el-radio-group v-model="selectedPreset" size="small" @change="applyPreset">
            <el-radio-button v-for="p in trainingPresets" :key="p.id" :label="p.id">
              {{ p.label }}
            </el-radio-button>
          </el-radio-group>
        </div>
        <div v-for="g in orderedGroups" :key="g.key" class="param-group">
          <template v-if="g.key !== 'advanced'">
            <h5 class="param-group-title">{{ g.label }}</h5>
            <el-row :gutter="16">
              <el-col v-for="spec in paramsByGroup[g.key]" :key="spec.key" :span="12">
                <el-form-item :label="spec.label" :prop="'training_config.' + spec.key">
                  <template v-if="isLoraParam(spec.key) && (trainingBackend === 'tinyllava' ? !['lora','qlora_int8'].includes(createForm.training_config.training_recipe) : !createForm.training_config.use_lora)">
                    <span class="disabled-hint">（关闭 LoRA 时无效）</span>
                  </template>
                  <template v-else-if="spec.key === 'train_split_ratio' && createForm.val_dataset_id">
                    <span class="disabled-hint">（已按文件指定验证集时无效）</span>
                  </template>
                  <template v-else-if="spec.key === 'eval_steps' && (createForm.training_config.evaluation_strategy || createForm.training_config.eval_strategy) === 'no'">
                    <span class="disabled-hint">（不评估时无效）</span>
                  </template>
                  <template v-else>
                    <el-select
                      v-if="spec.control === 'select'"
                      v-model="createForm.training_config[spec.key]"
                      :placeholder="spec.label"
                      style="width: 100%"
                    >
                      <el-option v-for="opt in spec.options" :key="opt.value" :label="opt.label" :value="opt.value" />
                    </el-select>
                    <el-slider
                      v-else-if="spec.control === 'slider'"
                      v-model="createForm.training_config[spec.key]"
                      :min="spec.min"
                      :max="spec.max"
                      :step="spec.step"
                      show-input
                    />
                    <el-input-number
                      v-else-if="spec.control === 'input-number'"
                      v-model="createForm.training_config[spec.key]"
                      :min="spec.min"
                      :max="spec.max"
                      :step="spec.step || 1"
                      style="width: 100%"
                    />
                    <el-switch v-else-if="spec.control === 'switch'" v-model="createForm.training_config[spec.key]" />
                  </template>
                </el-form-item>
              </el-col>
            </el-row>
          </template>
          <template v-else>
            <el-collapse>
              <el-collapse-item name="advanced">
                <template #title>
                  <span class="param-group-title">高级参数</span>
                </template>
                <el-row :gutter="16">
                  <el-col v-for="spec in paramsByGroup[g.key]" :key="spec.key" :span="12">
                    <el-form-item :label="spec.label" :prop="'training_config.' + spec.key">
                      <el-select
                        v-if="spec.control === 'select'"
                        v-model="createForm.training_config[spec.key]"
                        :placeholder="spec.label"
                        style="width: 100%"
                      >
                        <el-option v-for="opt in spec.options" :key="opt.value" :label="opt.label" :value="opt.value" />
                      </el-select>
                      <el-slider
                        v-else-if="spec.control === 'slider'"
                        v-model="createForm.training_config[spec.key]"
                        :min="spec.min"
                        :max="spec.max"
                        :step="spec.step"
                        show-input
                      />
                      <el-input-number
                        v-else-if="spec.control === 'input-number'"
                        v-model="createForm.training_config[spec.key]"
                        :min="spec.min"
                        :max="spec.max"
                        style="width: 100%"
                      />
                      <el-switch v-else-if="spec.control === 'switch'" v-model="createForm.training_config[spec.key]" />
                    </el-form-item>
                  </el-col>
                </el-row>
              </el-collapse-item>
            </el-collapse>
          </template>
        </div>
        <div v-if="estimateResult" class="estimate-box">
          <h5>显存/时间预估</h5>
          <div class="estimate-row">
            <span>单卡显存：约 {{ estimateResult.vram_per_gpu_gb }} GB</span>
            <span>预计步数：{{ estimateResult.estimated_steps }}</span>
            <span>预计耗时：约 {{ estimateResult.estimated_time_minutes }} 分钟</span>
          </div>
        </div>
          </div>

          <div v-show="createStep === 2" class="wizard-review">
            <el-descriptions :column="2" border>
              <el-descriptions-item label="任务名称">{{ createForm.name || '-' }}</el-descriptions-item>
              <el-descriptions-item label="训练源">{{ createSourceLabel }}</el-descriptions-item>
              <el-descriptions-item label="数据集">{{ datasets.find((d) => d.id === createForm.dataset_id)?.name || '-' }}</el-descriptions-item>
              <el-descriptions-item label="验证集">{{ datasets.find((d) => d.id === createForm.val_dataset_id)?.name || '按划分比例' }}</el-descriptions-item>
              <el-descriptions-item label="实验分组">{{ experimentOptions.find((e) => e.id === createForm.experiment_id)?.name || '不指定' }}</el-descriptions-item>
              <el-descriptions-item label="GPU">{{ createForm.gpu_count }} 卡 · {{ computeNodeOptions.find((n) => n.id === createForm.assigned_node_id)?.name || '自动分配' }}</el-descriptions-item>
              <el-descriptions-item v-if="createForm.assigned_gpu_indexes.length" label="指定 GPU" :span="2">
                GPU {{ createForm.assigned_gpu_indexes.join(', ') }}
              </el-descriptions-item>
              <el-descriptions-item v-if="estimateResult" label="预估" :span="2">
                单卡约 {{ estimateResult.vram_per_gpu_gb }} GB · {{ estimateResult.estimated_steps }} 步 · {{ estimateResult.estimated_time_minutes }} 分钟
              </el-descriptions-item>
            </el-descriptions>
          </div>
      </el-form>
      <div class="wizard-footer">
        <el-button @click="cancelCreate">取消</el-button>
        <el-button v-if="createStep > 0" @click="createStep -= 1">上一步</el-button>
        <el-button v-if="createStep < 2" type="primary" @click="nextCreateStep">下一步</el-button>
        <template v-else>
          <el-button plain @click="openSaveTemplate">保存为模板</el-button>
          <el-button type="primary" :loading="creating" @click="submitCreate">创建</el-button>
        </template>
      </div>
      </el-card>
    </div>

    <el-dialog v-model="showSaveTemplate" title="保存为任务模板" width="400px">
      <el-form ref="saveTplFormRef" :model="saveTplForm" label-width="80px">
        <el-form-item label="模板名称" required>
          <el-input v-model="saveTplForm.name" placeholder="输入模板名称" />
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="saveTplForm.description" type="textarea" rows="2" placeholder="选填" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showSaveTemplate = false">取消</el-button>
        <el-button type="primary" :loading="savingTemplate" @click="submitSaveTemplate">保存</el-button>
      </template>
    </el-dialog>

    <!-- 任务详情弹窗 -->
    <el-dialog v-model="showDetail" title="任务详情" width="720px" @open="startPollDetail" @close="stopPollDetail">
      <template v-if="detail">
        <el-descriptions :column="2" border class="detail-desc full-content" label-align="left" :label-width="100">
          <el-descriptions-item label="任务名称">{{ detail.name }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="statusType(detail.status)">{{ taskStatusLabel(detail.status) }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="训练源">{{ detail.source_name }}</el-descriptions-item>
          <el-descriptions-item label="数据集">{{ detail.dataset_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="验证集">{{ detail.val_dataset_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="实验分组">{{ detail.experiment_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="GPU 数量">{{ detail.gpu_count }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.run" label="真实训练批次">{{ detail.run.attempt }} · {{ detail.run.status }}</el-descriptions-item>
          <el-descriptions-item label="分配节点">{{ detail.assigned_node_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="分配 GPU">
            <span v-if="detail.assigned_gpu_indexes && detail.assigned_gpu_indexes.length">
              <el-tag v-for="i in detail.assigned_gpu_indexes" :key="i" size="small" class="gpu-tag">GPU{{ i }}</el-tag>
            </span>
            <span v-else>-</span>
          </el-descriptions-item>
          <el-descriptions-item label="训练时长">{{ detail.training_duration_display || '-' }}</el-descriptions-item>
          <el-descriptions-item label="创建人">{{ detail.created_by_username || '-' }}</el-descriptions-item>
        </el-descriptions>
        <div v-if="detail.training_backend === 'tinyllava'" class="detail-section">
          <h4>推理模型导出</h4>
          <p>状态：{{ exportStatusLabel(detail.export?.status) }} <span v-if="detail.export"> · 第 {{ detail.export.attempt }} 次导出</span></p>
          <p v-if="detail.export?.model_id">已注册模型 #{{ detail.export.model_id }}，可在模型管理中部署。</p>
          <el-alert v-if="detail.export?.error_message" :title="detail.export.error_message" type="error" :closable="false" />
          <el-button v-if="userStore.hasPermission('task:create') && detail.status === 'completed' && (!detail.export || ['failed', 'cancelled'].includes(detail.export.status))" @click="exportTaskModel">{{ detail.export ? '重试导出（不重新训练）' : '导出推理模型' }}</el-button>
          <el-button v-if="userStore.hasPermission('task:stop') && ['pending', 'converting', 'verifying'].includes(detail.export?.status)" @click="cancelTaskExport">取消导出</el-button>
          <el-button v-if="userStore.hasPermission('task:view') && detail.export" @click="readExportLogs">查看导出日志</el-button>
          <pre v-if="exportLogText" class="log-box" style="max-height: 260px; overflow: auto; white-space: pre-wrap">{{ exportLogText }}</pre>
        </div>
        <div v-if="detail.training_config && Object.keys(detail.training_config).length" class="detail-section">
          <h4>训练参数</h4>
          <el-descriptions :column="2" border size="small">
            <el-descriptions-item v-for="(val, key) in detail.training_config" :key="key" :label="formatTrainingParamLabel(key)">
              {{ formatTrainingParamValue(val) }}
            </el-descriptions-item>
          </el-descriptions>
        </div>
        <div class="detail-section">
          <h4>Loss 曲线</h4>
          <div ref="lossChartRef" class="chart" style="height: 220px"></div>
          <p v-if="detail.checkpoint_steps?.length || detail.best_checkpoint_step || detail.early_stopped_at_step" class="chart-legend-hint">
            <span v-if="detail.best_checkpoint_step" class="hint-item">竖线「最佳 eval」：验证集指标最优步数 {{ detail.best_checkpoint_step }}</span>
            <span v-if="detail.early_stopped_at_step" class="hint-item">竖线「早停」：训练于步数 {{ detail.early_stopped_at_step }} 提前结束</span>
          </p>
        </div>
        <div v-if="(detail.checkpoint_steps?.length || detail.best_checkpoint_step) && !['pending', 'preparing', 'running', 'finalizing', 'stopping'].includes(detail.status)" class="detail-section">
          <h4>保存的 Checkpoint</h4>
          <p class="checkpoint-desc">按配置的 save_steps 定期保存的 checkpoint，可用于断点续训或选用最佳步数模型。输出目录下会有 <code>checkpoint-&lt;步数&gt;</code> 子目录。</p>
          <div v-if="detail.checkpoint_steps?.length" class="checkpoint-tags">
            <el-tag
              v-for="s in detail.checkpoint_steps"
              :key="s"
              :type="s === detail.best_checkpoint_step ? 'success' : 'info'"
              size="small"
              class="checkpoint-tag"
            >
              <el-button v-if="userStore.hasPermission('task:create') && resumableSteps.includes(s)" link type="success" @click="resumeCheckpoint(detail.id, s)">从此处续训</el-button>
              Step {{ s }}{{ s === detail.best_checkpoint_step ? '（最佳 eval）' : '' }}
              <el-button
                v-if="userStore.hasPermission('task:view')"
                link
                type="primary"
                size="small"
                class="checkpoint-download-btn"
                :loading="checkpointDownloadKey === `${detail.id}:${s}`"
                :disabled="checkpointDownloadKey !== null"
                @click="downloadCheckpoint(detail.id, s)"
              >
                {{ checkpointDownloadKey === `${detail.id}:${s}` ? '下载中' : '下载' }}
              </el-button>
              <el-button
                v-if="userStore.hasPermission('model:evaluate')"
                link
                type="primary"
                size="small"
                class="checkpoint-eval-btn"
                @click="openCheckpointEval(detail.id, s)"
              >
                评估
              </el-button>
            </el-tag>
          </div>
          <p v-else class="checkpoint-empty">本任务未找到可下载的 checkpoint。若实际训练步数小于「保存间隔步数」，旧版本可能不会生成中间目录；新版本会在训练结束时额外保存最终 checkpoint。</p>
        </div>
        <div class="detail-section">
          <h4>训练日志</h4>
          <div class="log-box" ref="logBoxRef">{{ detail.logs || '暂无日志' }}</div>
        </div>
        <div v-if="detail.status === 'failed' && detail.error_message" class="detail-section">
          <h4>失败原因</h4>
          <div class="error-message">{{ detail.error_message }}</div>
        </div>
      </template>
      <template #footer>
        <el-button v-if="detail?.script_command" type="primary" plain @click="openCommandDialog(detail)">查看命令</el-button>
        <el-button v-if="detail?.status === 'failed' && userStore.hasPermission('task:create')" type="primary" :loading="retryingId === detail?.id" @click="handleRetry(detail)">
          重试任务
        </el-button>
        <el-button @click="showDetail = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- 查看命令弹窗 -->
    <el-dialog v-model="showCommand" title="训练脚本命令" width="720px">
      <div class="script-box">
        <pre>{{ commandScript }}</pre>
      </div>
      <template #footer>
        <el-button type="primary" @click="copyCommand">
          <el-icon><DocumentCopy /></el-icon>
          复制命令
        </el-button>
        <el-button @click="showCommand = false">关闭</el-button>
      </template>
    </el-dialog>
    <!-- 对 Checkpoint 评估抽屉 -->
    <el-drawer v-model="showCheckpointEvalDrawer" title="对 Checkpoint 评估" size="520px" :close-on-click-modal="false">
      <EvaluationForm
        ref="checkpointEvalFormRef"
        :initial-target="checkpointEvalTarget"
        :model-options="[]"
        :task-options="[]"
        :dataset-options="checkpointEvalDatasets"
        :checkpoint-steps="[]"
        @submit="onCheckpointEvalSubmit"
      />
      <template #footer>
        <el-button @click="showCheckpointEvalDrawer = false">取消</el-button>
        <el-button type="primary" :loading="checkpointEvalSubmitting" @click="checkpointEvalFormRef?.validateAndSubmit()">确定</el-button>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { ref, reactive, computed, watch, onMounted, onUnmounted, nextTick } from 'vue'
import * as echarts from 'echarts'
import { ElMessage, ElMessageBox } from 'element-plus'
import { DocumentCopy, QuestionFilled, Plus } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { tasksApi, datasetsApi, baseModelsApi, modelsApi, usersApi, experimentsApi, taskTemplatesApi, evaluationsApi, computeNodesApi } from '@/api'
import EmptyState from '@/components/EmptyState.vue'
import ActiveFilterHint from '@/components/ActiveFilterHint.vue'
import EvaluationForm from '@/components/EvaluationForm.vue'
import { taskStatusLabel, exportStatusLabel, statusTagType } from '@/utils/status'
import { buildApiUrl } from '@/utils/request'

const route = useRoute()
const userStore = useUserStore()
const router = useRouter()

const loading = ref(false)
const experimentFilter = ref(null)
const experimentOptions = ref([])
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const statusFilter = ref('')
const search = ref('')
const gpuFilter = ref('')
const creatorFilter = ref(null)
const creatorOptions = ref([])
const createdAtRange = ref(null)
const sortBy = ref('created_at')
const sortOrder = ref('desc')
const showMoreFilters = ref(false)
const showExtraCols = ref(false)
const createStep = ref(0)
const listReady = ref(false)
let searchTimer = null

const TASK_SORT_LABELS = {
  created_at: '创建时间',
  name: '名称',
  status: '状态',
  gpu_count: 'GPU 数量',
  progress: '进度',
  id: 'ID'
}

const extraFilterItems = computed(() => {
  const items = []
  if (gpuFilter.value) items.push({ key: 'gpu', label: 'GPU 数量', text: `${gpuFilter.value} 卡` })
  if (experimentFilter.value != null) {
    const exp = experimentOptions.value.find((e) => e.id === experimentFilter.value)
    items.push({ key: 'experiment', label: '实验分组', text: exp?.name || `#${experimentFilter.value}` })
  }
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
      text: `${TASK_SORT_LABELS[sortBy.value] || sortBy.value} ${sortOrder.value === 'asc' ? '正序' : '倒序'}`
    })
  }
  return items
})

function clearExtraFilter(key) {
  if (key === 'gpu') gpuFilter.value = ''
  else if (key === 'experiment') experimentFilter.value = null
  else if (key === 'creator') creatorFilter.value = null
  else if (key === 'createdAt') createdAtRange.value = null
  else if (key === 'sort') {
    sortBy.value = 'created_at'
    sortOrder.value = 'desc'
  }
}

function clearExtraFilters() {
  gpuFilter.value = ''
  experimentFilter.value = null
  creatorFilter.value = null
  createdAtRange.value = null
  sortBy.value = 'created_at'
  sortOrder.value = 'desc'
}

const showCreate = ref(false)
const createFormRef = ref()
const trainingParamsSpec = ref([])
const exportLogText = ref('')
const trainingBackend = ref('simulated')
const trainingDefaults = ref({})
const trainingPresets = ref([])
const trainingGroupLabels = ref({})
const selectedPreset = ref('lora_default')
const createForm = reactive({
  name: '',
  source_type: 'base',
  source_id: null,
  dataset_id: null,
  val_dataset_id: null,
  experiment_id: null,
  gpu_count: 1,
  assigned_node_id: null,
  assigned_gpu_indexes: [],
  training_config: {}
})
const assignedNodeGpus = ref([])
const assignedGpuLoading = ref(false)
const createRules = {
  name: [{ required: true, message: '请输入任务名称', trigger: 'blur' }],
  source_type: [{ required: true, message: '请选择训练源类型', trigger: 'change' }],
  source_id: [{ required: true, message: '请选择模型', trigger: 'change' }],
  dataset_id: [{ required: true, message: '请选择数据集', trigger: 'change' }]
}
const baseModels = ref([])
const finetunedModels = ref([])
const datasets = ref([])
const computeNodeOptions = ref([])
const sourceVendor = computed(() => {
  const models = createForm.source_type === 'base' ? baseModels.value : finetunedModels.value
  return models.find((model) => model.id === createForm.source_id)?.hardware_type === 'ascend' ? 'ascend' : 'nvidia'
})
const matchingComputeNodes = computed(() => computeNodeOptions.value.filter((node) => (node.vendor || 'nvidia') === sourceVendor.value))
watch(sourceVendor, () => {
  if (createForm.assigned_node_id && !matchingComputeNodes.value.some((node) => node.id === createForm.assigned_node_id)) {
    createForm.assigned_node_id = null
    onAssignedNodeChange()
  }
})
const creating = ref(false)
const retryingId = ref(null)
const resumableSteps = ref([])
const estimateResult = ref(null)
const showSaveTemplate = ref(false)
const saveTplFormRef = ref(null)
const saveTplForm = reactive({ name: '', description: '' })
const savingTemplate = ref(false)

const showDetail = ref(false)
const detail = ref(null)
const showCommand = ref(false)
const commandScript = ref('')
const lossChartRef = ref()
const logBoxRef = ref()
let detailPollTimer = null
let listPollTimer = null
const showCheckpointEvalDrawer = ref(false)
const checkpointEvalFormRef = ref()
const checkpointEvalTarget = ref(null)
const checkpointEvalDatasets = ref([])
const checkpointEvalSubmitting = ref(false)
const checkpointDownloadKey = ref(null)

function statusType(s) {
  return statusTagType(s)
}

const createSourceLabel = computed(() => {
  if (createForm.source_type === 'base') {
    const m = baseModels.value.find((x) => x.id === createForm.source_id)
    return m ? `${m.name} (${m.version})` : '-'
  }
  const m = finetunedModels.value.find((x) => x.id === createForm.source_id)
  return m ? `${m.name} ${m.version}` : '-'
})

function openCreate() {
  resetCreate()
  createStep.value = 0
  showCreate.value = true
}

function cancelCreate() {
  showCreate.value = false
  createStep.value = 0
  resetCreate()
}

async function nextCreateStep() {
  if (createStep.value === 0) {
    try {
      await createFormRef.value.validateField(['name', 'source_type', 'source_id', 'dataset_id'])
    } catch {
      return
    }
  }
  createStep.value += 1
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

function formatDate(s) {
  if (!s) return '-'
  return new Date(s).toLocaleString('zh-CN')
}

function onSourceTypeChange() {
  createForm.source_id = null
}

function gpuOccupancyHint(gpu) {
  const assignments = gpu?.assignments || []
  if (assignments.some((item) => item.type === 'process')) return '硬件占用中'
  if (assignments.some((item) => item.type === 'task')) return '训练占用中'
  if (assignments.some((item) => item.type === 'model')) return '部署占用中'
  return '占用中'
}

async function onAssignedNodeChange() {
  createForm.assigned_gpu_indexes = []
  assignedNodeGpus.value = []
  if (!createForm.assigned_node_id) return
  assignedGpuLoading.value = true
  try {
    const res = await computeNodesApi.getGpuUsage(createForm.assigned_node_id)
    assignedNodeGpus.value = res.gpus || []
  } catch (e) {
    assignedNodeGpus.value = []
    ElMessage.warning('GPU 占用信息加载失败，可不指定具体 GPU')
  } finally {
    assignedGpuLoading.value = false
  }
}

function onGpuCountChange() {
  if (createForm.assigned_gpu_indexes.length > createForm.gpu_count) {
    createForm.assigned_gpu_indexes = createForm.assigned_gpu_indexes.slice(0, createForm.gpu_count)
  }
}

async function loadData() {
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize.value, status: statusFilter.value, search: search.value, sort_by: sortBy.value, sort_order: sortOrder.value }
    if (gpuFilter.value) params.gpu_count = Number(gpuFilter.value)
    if (creatorFilter.value != null) params.created_by = creatorFilter.value
    if (experimentFilter.value != null) params.experiment_id = experimentFilter.value
    if (createdAtRange.value && createdAtRange.value.length === 2) {
      params.created_at_start = createdAtRange.value[0]
      params.created_at_end = createdAtRange.value[1]
    }
    const res = await tasksApi.list(params)
    items.value = res.items
    total.value = res.total
    const hasRunning = (res.items || []).some((t) => (['pending', 'preparing', 'running', 'finalizing', 'stopping'].includes(t.status) || ['pending', 'converting', 'verifying'].includes(t.export?.status)))
    if (hasRunning) startListPoll()
    else stopListPoll()
  } finally {
    loading.value = false
  }
}

async function loadOptions() {
  try {
    const [dm, bm, fm, specRes, usersOpt, expOpt, nodeOpt] = await Promise.all([
      datasetsApi.list({ page: 1, page_size: 100 }),
      baseModelsApi.listAll().catch(() => []),
      modelsApi.listAll().catch(() => []),
      tasksApi.getTrainingParamsSpec().catch(() => ({ items: [] })),
      usersApi.listOptions().catch(() => []),
      experimentsApi.listOptions().catch(() => []),
      computeNodesApi.listOptions().catch(() => [])
    ])
    datasets.value = dm.items || []
    baseModels.value = Array.isArray(bm) ? bm : []
    finetunedModels.value = Array.isArray(fm) ? fm : []
    creatorOptions.value = Array.isArray(usersOpt) ? usersOpt : []
    experimentOptions.value = Array.isArray(expOpt) ? expOpt : []
    computeNodeOptions.value = Array.isArray(nodeOpt) ? nodeOpt : []
    trainingBackend.value = specRes?.backend || 'simulated'
    trainingDefaults.value = specRes?.defaults || {}
    if (trainingBackend.value === 'tinyllava') {
      finetunedModels.value = finetunedModels.value.filter((m) => (specRes.supported_finetuned_model_ids || []).includes(m.id))
      baseModels.value = baseModels.value.filter((m) => (specRes.supported_base_model_ids || []).includes(m.id))
    }
    trainingParamsSpec.value = specRes?.items || []
    trainingPresets.value = specRes?.presets || []
    trainingGroupLabels.value = specRes?.groups || { basic: '基础参数', lr: '学习率', lora: 'LoRA / QLoRA', eval_save: '评估与保存', advanced: '高级参数' }
    initTrainingConfigDefaults()
    if (trainingPresets.value.length) selectedPreset.value = 'lora_default'
    applyPreset(selectedPreset.value)
  } catch (e) {
    datasets.value = []
    baseModels.value = []
    finetunedModels.value = []
  }
}

const paramsByGroup = computed(() => {
  const map = {}
  for (const s of trainingParamsSpec.value) {
    const g = s.group || 'basic'
    if (!map[g]) map[g] = []
    map[g].push(s)
  }
  return map
})

const orderedGroups = computed(() => {
  const order = ['basic', 'lr', 'lora', 'eval_save', 'advanced']
  const labels = trainingGroupLabels.value
  return order.filter((k) => labels[k]).map((k) => ({ key: k, label: labels[k] }))
})

function isLoraParam(key) {
  return ['lora_r', 'lora_alpha', 'lora_dropout', 'quantization_bits'].includes(key)
}

async function exportTaskModel() {
  try {
    await tasksApi.exportModel(detail.value.id)
    exportLogText.value = ''
    await openDetail(detail.value.id)
    ElMessage.success('导出已入队')
  } catch (e) { ElMessage.error(e?.response?.data?.message || '导出失败') }
}
async function cancelTaskExport() {
  try {
    await tasksApi.stopExport(detail.value.id, detail.value.export.id)
    ElMessage.success('已请求取消导出')
  } catch (e) { ElMessage.error(e?.response?.data?.message || '取消失败') }
}
async function readExportLogs() {
  try {
    const res = await tasksApi.exportLogs(detail.value.id, detail.value.export.id)
    exportLogText.value = res.text || '暂无日志'
  } catch (e) { ElMessage.error(e?.response?.data?.message || '读取日志失败') }
}

async function fetchEstimate() {
  if (!showCreate.value || !createForm.source_id || !createForm.dataset_id) {
    estimateResult.value = null
    return
  }
  const cfg = createForm.training_config || {}
  const modelSize = createForm.source_type === 'base'
    ? (baseModels.value.find((m) => m.id === createForm.source_id)?.size_gb ?? 7)
    : (finetunedModels.value.find((m) => m.id === createForm.source_id)?.size_gb ?? 7)
  const sampleCount = datasets.value.find((d) => d.id === createForm.dataset_id)?.sample_count ?? 1000
  try {
    const res = await tasksApi.estimate({
      model_size_gb: modelSize,
      sample_count: sampleCount,
      batch_size: cfg.per_device_train_batch_size ?? 4,
      grad_accum: cfg.gradient_accumulation_steps ?? 4,
      epochs: cfg.num_train_epochs ?? 3,
      max_seq_length: cfg.model_max_length ?? cfg.max_seq_length ?? 512,
      use_lora: trainingBackend.value === 'tinyllava' ? cfg.training_recipe !== 'common' : (cfg.use_lora ?? true),
      quantization_bits: cfg.quantization_bits ?? 0,
      gpu_count: createForm.gpu_count ?? 1,
      gradient_checkpointing: cfg.gradient_checkpointing ?? false
    })
    estimateResult.value = res
  } catch {
    estimateResult.value = null
  }
}

function initTrainingConfigDefaults() {
  const cfg = { ...trainingDefaults.value }
  for (const s of trainingParamsSpec.value) {
    cfg[s.key] = s.default
  }
  createForm.training_config = cfg
}

function applyPreset(presetId) {
  const preset = trainingPresets.value.find((p) => p.id === presetId)
  if (!preset?.config) return
  const cfg = { ...createForm.training_config }
  for (const [k, v] of Object.entries(preset.config)) {
    if (k in cfg) cfg[k] = v
  }
  createForm.training_config = cfg
}

function resetCreate() {
  createForm.name = ''
  createForm.source_type = 'base'
  createForm.source_id = null
  createForm.dataset_id = null
  createForm.val_dataset_id = null
  createForm.experiment_id = null
  createForm.gpu_count = 1
  createForm.assigned_node_id = null
  createForm.assigned_gpu_indexes = []
  assignedNodeGpus.value = []
  selectedPreset.value = 'lora_default'
  estimateResult.value = null
  initTrainingConfigDefaults()
  applyPreset('lora_default')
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
  fp16: 'FP16',
  eval_strategy: '评估策略',
  eval_steps: '评估间隔步数',
  save_steps: '保存间隔步数',
  save_total_limit: '最多保留 checkpoint 数',
  gradient_checkpointing: '梯度检查点',
  early_stopping_patience: '早停 patience',
  early_stopping_metric: '早停监控指标'
}

function formatTrainingParamLabel(key) {
  return TRAINING_PARAM_LABELS[key] || key
}

function formatTrainingParamValue(val) {
  if (typeof val === 'boolean') return val ? '是' : '否'
  if (typeof val === 'number' && val < 0.001 && val > 0) return val.toExponential(2)
  return String(val)
}

function openSaveTemplate() {
  saveTplForm.name = createForm.name ? `${createForm.name}（模板）` : ''
  saveTplForm.description = ''
  showSaveTemplate.value = true
}

async function submitSaveTemplate() {
  if (!saveTplForm.name?.trim()) {
    ElMessage.warning('请输入模板名称')
    return
  }
  savingTemplate.value = true
  try {
    await taskTemplatesApi.create({
      name: saveTplForm.name.trim(),
      description: saveTplForm.description?.trim() || '',
      config: {
        source_type: createForm.source_type,
        source_id: createForm.source_id,
        dataset_id: createForm.dataset_id,
        val_dataset_id: createForm.val_dataset_id || null,
        experiment_id: createForm.experiment_id || null,
        gpu_count: createForm.gpu_count,
        training_config: { ...createForm.training_config }
      }
    })
    ElMessage.success('模板已保存')
    showSaveTemplate.value = false
  } finally {
    savingTemplate.value = false
  }
}

async function submitCreate() {
  await createFormRef.value.validate()
  if (
    createForm.assigned_node_id &&
    createForm.assigned_gpu_indexes.length > 0 &&
    createForm.assigned_gpu_indexes.length !== Number(createForm.gpu_count)
  ) {
    ElMessage.warning(`需选择 ${createForm.gpu_count} 张 GPU 或全部留空由节点自动分配`)
    return
  }
  creating.value = true
  try {
    await tasksApi.create({
      name: createForm.name,
      source_type: createForm.source_type,
      source_id: Number(createForm.source_id),
      dataset_id: Number(createForm.dataset_id),
      val_dataset_id: createForm.val_dataset_id ? Number(createForm.val_dataset_id) : null,
      experiment_id: createForm.experiment_id ? Number(createForm.experiment_id) : null,
      gpu_count: Number(createForm.gpu_count) || 1,
      assigned_node_id: createForm.assigned_node_id ? Number(createForm.assigned_node_id) : null,
      assigned_gpu_indexes: createForm.assigned_gpu_indexes.length
        ? createForm.assigned_gpu_indexes.map((v) => Number(v))
        : null,
      training_config: { ...createForm.training_config }
    })
    ElMessage.success('任务已创建')
    showCreate.value = false
    createStep.value = 0
    loadData()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.response?.data?.message || '创建失败')
  } finally {
    creating.value = false
  }
}

async function resumeCheckpoint(id, step) {
  try {
    await tasksApi.resume(id, step)
    ElMessage.success('断点续训已入队')
    await openDetail(id)
  } catch (e) { ElMessage.error(e?.response?.data?.message || '无法恢复该 checkpoint') }
}

async function openDetail(id) {
  exportLogText.value = ''
  detail.value = await tasksApi.get(id)
  resumableSteps.value = (await tasksApi.getCheckpoints(id)).resumable_steps || []
  showDetail.value = true
}

async function openCommandDialog(row) {
  if (row.script_command) {
    commandScript.value = row.script_command
  } else {
    const full = await tasksApi.get(row.id)
    commandScript.value = full.script_command || '暂无训练命令'
  }
  showCommand.value = true
}

function copyCommand() {
  navigator.clipboard.writeText(commandScript.value).then(() => {
    ElMessage.success('命令已复制到剪贴板')
  }).catch(() => {
    ElMessage.error('复制失败')
  })
}

async function downloadCheckpoint(taskId, step) {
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

async function openCheckpointEval(taskId, step) {
  checkpointEvalTarget.value = { target_type: 'checkpoint', task_id: taskId, checkpoint_step: step }
  try {
    const res = await datasetsApi.list({ page: 1, page_size: 500 })
    checkpointEvalDatasets.value = res.items || []
  } catch {
    checkpointEvalDatasets.value = []
  }
  showCheckpointEvalDrawer.value = true
}

async function onCheckpointEvalSubmit(payload) {
  checkpointEvalSubmitting.value = true
  try {
    const res = await evaluationsApi.create(payload)
    ElMessage.success('评估已创建')
    showCheckpointEvalDrawer.value = false
    router.push({ name: 'EvaluationDetail', params: { id: res.id } })
  } catch (e) {
    ElMessage.error(e?.response?.data?.message || e?.message || '创建失败')
  } finally {
    checkpointEvalSubmitting.value = false
  }
}

function drawLossChart() {
  if (!lossChartRef.value) return
  const d = detail.value
  const mm = d?.mlflow_metrics || {}
  const steps = mm.steps || (d?.loss_history?.length ? d.loss_history.map((_, i) => i + 1) : [])
  const trainLoss = mm.train_loss || d?.loss_history || []
  if (!steps.length || !trainLoss.length) return
  const chart = echarts.getInstanceByDom(lossChartRef.value) || echarts.init(lossChartRef.value)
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
}

async function startPollDetail() {
  if (!detail.value) return
  const poll = async () => {
    if (!showDetail.value || !detail.value) return
    detail.value = await tasksApi.get(detail.value.id)
    await nextTick()
    drawLossChart()
    if (logBoxRef.value) logBoxRef.value.scrollTop = logBoxRef.value.scrollHeight
    if (!['running', 'pending', 'preparing', 'finalizing', 'stopping'].includes(detail.value.status) && !['pending', 'converting', 'verifying'].includes(detail.value.export?.status)) stopPollDetail()
  }
  await poll()
  detailPollTimer = setInterval(poll, 1500)
}

function startListPoll() {
  if (listPollTimer) return
  listPollTimer = setInterval(() => {
    const hasRunning = items.value.some((t) => (['pending', 'preparing', 'running', 'finalizing', 'stopping'].includes(t.status) || ['pending', 'converting', 'verifying'].includes(t.export?.status)))
    if (hasRunning) loadData()
  }, 3000)
}

function stopListPoll() {
  if (listPollTimer) {
    clearInterval(listPollTimer)
    listPollTimer = null
  }
}

function stopPollDetail() {
  if (detailPollTimer) {
    clearInterval(detailPollTimer)
    detailPollTimer = null
  }
}

async function handleStop(row) {
  try {
    await tasksApi.stop(row.id)
    ElMessage.success('已发送停止请求')
    loadData()
  } catch (_) {}
}

async function handleRetry(row) {
  retryingId.value = row.id
  try {
    await tasksApi.retry(row.id)
    ElMessage.success('已重新启动任务')
    loadData()
    if (showDetail.value && detail.value?.id === row.id) {
      detail.value = await tasksApi.get(row.id)
      startPollDetail()
    }
  } catch (_) {}
  finally {
    retryingId.value = null
  }
}

async function handleCopy(row) {
  const full = await tasksApi.get(row.id)
  createForm.name = (full.name || '未命名') + '-副本'
  createForm.source_type = full.base_model_id ? 'base' : 'finetuned'
  createForm.source_id = full.base_model_id || full.parent_model_id
  createForm.dataset_id = full.dataset_id
  createForm.val_dataset_id = full.val_dataset_id ?? null
  createForm.gpu_count = full.gpu_count || 1
  createForm.assigned_node_id = full.assigned_node_id || null
  createForm.assigned_gpu_indexes = []
  assignedNodeGpus.value = []
  if (createForm.assigned_node_id) {
    await onAssignedNodeChange()
  }
  const defaults = {}
  for (const s of trainingParamsSpec.value) defaults[s.key] = s.default
  createForm.training_config = full.training_config && Object.keys(full.training_config).length
    ? { ...defaults, ...full.training_config }
    : { ...defaults }
  selectedPreset.value = 'custom'
  createStep.value = 0
  showCreate.value = true
}

async function handleDelete(row) {
  try {
    await ElMessageBox.confirm('确定要删除该任务吗？', '删除确认', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning'
    })
    await tasksApi.delete(row.id)
    ElMessage.success('删除成功')
    if (showDetail.value && detail.value?.id === row.id) showDetail.value = false
    loadData()
  } catch (_) {}
}

watch(
  () => [showCreate.value, createForm.source_id, createForm.source_type, createForm.dataset_id, createForm.gpu_count, createForm.training_config],
  () => {
    if (showCreate.value) fetchEstimate()
  },
  { deep: true }
)

watch(
  () => [statusFilter.value, gpuFilter.value, experimentFilter.value, creatorFilter.value, createdAtRange.value, sortBy.value, sortOrder.value],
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
  if (route.query.status) statusFilter.value = String(route.query.status)
  loadData()
  await loadOptions()
  listReady.value = true
  const fromTpl = route.query.fromTemplate
  const detailId = route.query.detail
  if (fromTpl) {
    try {
      const tpl = await taskTemplatesApi.get(Number(fromTpl))
      const cfg = tpl.config || {}
      createForm.source_type = cfg.source_type || 'base'
      createForm.source_id = cfg.source_id ?? null
      createForm.dataset_id = cfg.dataset_id ?? null
      createForm.val_dataset_id = cfg.val_dataset_id ?? null
      createForm.experiment_id = cfg.experiment_id ?? null
      createForm.gpu_count = cfg.gpu_count ?? 1
      if (cfg.training_config && Object.keys(cfg.training_config).length) {
        createForm.training_config = { ...createForm.training_config, ...cfg.training_config }
      }
      createForm.name = ''
      createStep.value = 0
      showCreate.value = true
    } catch (_) {
      ElMessage.error('模板加载失败')
    }
  }
  if (detailId) {
    openDetail(Number(detailId))
  }
})

onUnmounted(() => {
  stopPollDetail()
  stopListPoll()
})
</script>

<style scoped>
.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}
.toolbar {
  margin-bottom: 12px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.toolbar-more {
  margin-bottom: 16px;
  padding-top: 4px;
}
.create-wizard .wizard-steps {
  margin-bottom: 24px;
}
.wizard-form {
  max-width: 920px;
  margin: 0 auto;
}
.wizard-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 24px;
  padding-top: 16px;
  border-top: 1px solid var(--border-color);
}
.wizard-review {
  max-width: 800px;
  margin: 0 auto;
}
.tasks-page :deep(.el-table th.el-table__cell) { white-space: nowrap; }
.pagination { margin-top: 16px; justify-content: flex-end; }
.estimate-box {
  margin-top: 16px;
  padding: 12px 16px;
  background: #f5f7fa;
  border-radius: 6px;
}
.estimate-box h5 { margin: 0 0 8px; font-size: 13px; color: #606266; }
.estimate-row { display: flex; flex-wrap: wrap; gap: 16px; font-size: 13px; color: #303133; }
.detail-desc { margin-bottom: 20px; }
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
.checkpoint-desc { margin: 0 0 12px; font-size: 13px; color: var(--el-text-color-regular); }
.checkpoint-desc code { font-size: 12px; background: var(--el-fill-color-light); padding: 2px 6px; border-radius: 4px; }
.checkpoint-tags { display: flex; flex-wrap: wrap; gap: 8px; }
.checkpoint-tag { flex-shrink: 0; }
.checkpoint-download-btn { margin-left: 6px; vertical-align: middle; }
.checkpoint-empty { margin: 0; font-size: 13px; color: var(--el-text-color-secondary); }
.log-box {
  max-height: 240px;
  overflow-y: auto;
  background: #1e1e1e;
  color: #d4d4d4;
  padding: 12px;
  font-family: monospace;
  font-size: 12px;
  white-space: pre-wrap;
  border-radius: 4px;
}
.error-message {
  padding: 12px;
  background: rgba(239, 68, 68, 0.1);
  color: var(--el-color-danger);
  border-radius: var(--radius-sm);
  font-size: 13px;
}
.preset-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}
.preset-label { font-size: 13px; color: var(--text-secondary); }
.param-group { margin-bottom: 20px; }
.param-group-title {
  margin: 0 0 12px;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.param-group .el-collapse { --el-collapse-header-bg-color: transparent; }
.disabled-hint { font-size: 12px; color: var(--el-text-color-placeholder); }
.label-tip { margin-left: 4px; font-size: 14px; color: var(--el-text-color-secondary); cursor: help; vertical-align: middle; }
.script-box {
  max-height: 400px;
  overflow: auto;
  background: #1e1e1e;
  color: #d4d4d4;
  padding: 16px;
  border-radius: 4px;
  font-family: monospace;
  font-size: 12px;
  white-space: pre-wrap;
}
.gpu-tag {
  margin-right: 4px;
  margin-bottom: 2px;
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
