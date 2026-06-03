---
description: 用 Playwright planner 代理为指定功能生成测试计划
---

使用 `@playwright-test-planner` 子代理为下面的功能制定测试计划。

- 待测功能：$ARGUMENTS
- 种子文件：`frontend/e2e/seed.spec.ts`
- 计划保存到：`frontend/specs/` 目录下，文件名形如 `<feature>.plan.md`

注意：开始前确保前端（http://localhost:5173）和后端（http://localhost:8000）已启动，代理会用真实浏览器探索页面。
