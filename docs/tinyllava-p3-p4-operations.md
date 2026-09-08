# TinyLLaVA P3/P4 单机运行说明

已复核 Cursor 接续提交 d75058b 及后续修复，原有改动保留。阶段验收见 `training/tinyllava/p3-report.json` 和 `p4-report.json`。

## 已实现与验证

- 纯文本监督数据、独立验证集、真实 eval loss、早停。
- checkpoint 完整保存、取消后新 attempt 恢复；任务 19 从 checkpoint-5 恢复至第 30 步。
- 单机单卡和双卡 LoRA；双卡原子占卡，训练与部署共用租约。
- 0.5B 和 3B LoRA；0.5B 全量微调、连接器训练、pretrain 模板、8-bit QLoRA 训练后合并 BF16。
- 原生权重保存重载、转换、独立模型版本注册；3B 已通过部署后的红/蓝图片 API 测试。

上述为小样本工程验收，不代表业务数据上的效果验收。多节点已按用户要求延期。当前锁定 Factory 仅实现 qlora_int8，未开放 4-bit；视觉塔保持冻结，精度使用 BF16。并非 Factory 所有参数组合均已经验证。

## 配置及扩展模型

`backend/.env.example` 包含训练后端、独立 Python、数据与运行根目录、节点 host、推理账户及 `TINYLLAVA_MODEL_PROFILES`。服务器生产配置放在 `.env`，不提交凭据。

`training/tinyllava/model-profiles.json` 管理旧 serving 路径到原生训练目录的映射。`HXPROJECT_ROOT` 一级目录内的新原生模型按 config 架构发现，不按 0.5B/3B 名称限制。当前适配链为 Qwen2/Qwen2.5 + SigLIP；不同参数规模仍须满足显存和 checkpoint/processor 要求。其他语言模型或视觉架构需要新增适配及验收，不能直接承诺任意模型可用。

Factory 源码只有 `lora_recipe.py` 的 `peft_config` 属性兼容补丁，记录于 `factory-compat.patch`；平台训练入口、数据、参数和产物逻辑维护在 LLM-manager 仓库。Xinference 另有针对新训练 UID 的模板补丁。

## 数据与参数

图文 ZIP 使用 train.json 和 images/。纯文本支持 JSON/JSONL 的 conversations、prompt/response、instruction/output，CSV 对应列，TXT 必须是 JSONL 问答记录；无标注文章不能直接作监督样本。

新任务使用 Factory 字段 `training_recipe`、`tune_type_llm`、`tune_type_connector`、`conv_version`、`model_max_length`、`evaluation_strategy` 等。旧任务快照通过兼容读取保留，前端不再提交 use_lora/max_seq_length 等旧字段。只有完整且可恢复的失败/取消 checkpoint 提供续训入口，沿用 task:create 权限。

## 导出复核修正

旧的字符串子串匹配可能把相反含义也视为一致，现已移除。导出时独立核对原生和 serving checkpoint 的每个 tensor：名称映射、数量、形状、dtype 和数值必须完全一致，缺失、多余或变更均失败；随后执行真实 vLLM 生成。

报告分别记录 `weight_verification` 和 `generation_matches`。生成文本不完全相同会如实保留，不再声称语义一致。`matches` 表示完整权重转换校验加生成成功，并非生成文本完全一致。连接器 pretrain 样本原生回答较长而 vLLM 回答较短，复核结果单独记录在 `p4-export-recheck.json`。

运行复核使用 llm 服务账户、可访问的工作目录及数据盘缓存。不要以仅有 serving 读取权限的推理账户读取 mode 600 的原生训练权重。
