---
description: 串联 planner→generator→healer 完成端到端测试覆盖
---

为下面的功能产出完整的端到端测试覆盖。开始前确保前端（http://127.0.0.1:5173）与后端（http://127.0.0.1:8000）已启动。

- 待测功能：$ARGUMENTS
- 种子文件：`frontend/e2e/seed.spec.ts`
- 测试计划：`frontend/specs/<feature>.plan.md`
- 生成用例目录：`frontend/e2e/`

请依次执行（串行，不要并行）：

1. 调用 `@playwright-test-planner`：探索该功能并把测试计划写入 `frontend/specs/<feature>.plan.md`。
2. 对计划中的每个用例（1.1、1.2 ……）逐一调用 `@playwright-test-generator`，把对应 `.spec.ts` 生成到 `frontend/e2e/`。
3. 调用 `@playwright-test-healer`：运行全部测试并逐个修复失败用例，直到通过或合理地标记 `test.fixme()`。
4. 为每个生成的测试文件保留详细报告：`frontend/specs/<test-file-base>.report.md`。
5. 生成或更新汇总报告：`frontend/specs/e2e-test-execution-report.md`，逐项列出计划中的测试点、执行结果、失败详情、部分覆盖/未覆盖原因和后续建议。

报告必须明确区分“已自动化通过”“部分自动化通过”“失败”“跳过/未执行”。不要把未执行或只验证入口的场景写成全量通过。
