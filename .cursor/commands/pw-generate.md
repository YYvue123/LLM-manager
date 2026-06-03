---
description: 用 Playwright generator 代理把测试计划转成可执行用例
---

使用 `@playwright-test-generator` 子代理，根据测试计划生成可执行的 Playwright 用例。

- 测试计划文件：$ARGUMENTS（例如 `frontend/specs/datasets.plan.md`，可附带要生成的小节如 1.1）
- 种子文件：`frontend/e2e/seed.spec.ts`
- 生成的 `.spec.ts` 写入：`frontend/e2e/` 目录
- 每个生成的测试文件都必须运行并生成详细测试报告，除非用户明确要求只生成代码
- 单文件报告保存到：`frontend/specs/<test-file-base>.report.md`
- 多文件生成/执行时，同时生成或更新汇总报告：`frontend/specs/e2e-test-execution-report.md`
- 报告必须包含：测试计划来源、测试文件、执行命令、执行时间、环境/baseURL、浏览器项目、每个测试点、每个断言/步骤结果、失败详情、未覆盖/部分覆盖原因、后续建议
- 不允许把“部分覆盖”描述成“全量测试完成”；计划中的未测点必须在报告里逐项说明

逐条场景执行、实时校验选择器与断言，每个用例单独成文件。
