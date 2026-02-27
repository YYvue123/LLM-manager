# LLM 微调平台

企业内部 LLM 微调管理系统，包含完整前后端。

## 技术架构

- **Frontend**: Vue3 + Vite + Element Plus + Pinia + Vue Router + Axios + ECharts
- **Backend**: FastAPI
- **Auth**: JWT
- **Storage**: 本地文件系统
- **DB**: SQLite
- **Tracking**: Mock MLflow（模拟）
- **Training**: Mock 任务模拟器（async + background task）

## 快速开始

### 1. 后端

```bash
cd backend
pip install -r requirements.txt
python init_db.py    # 初始化数据库并创建默认用户 admin/admin123
python run.py       # 启动后端，默认 http://localhost:8000
```

### 2. 前端

```bash
cd frontend
npm install
npm run dev         # 启动前端，默认 http://localhost:5173
```

### 3. 登录

- 用户名: `admin`
- 密码: `admin123`

## 功能说明

| 页面 | 功能 |
|------|------|
| 登录 | 表单验证、错误提示、JWT 持久化 |
| 仪表盘 | 统计卡片、任务趋势图、GPU 使用率 |
| 数据集 | 上传、分页、搜索、详情、删除、文件大小/版本 |
| 基础模型 | 增删改查、预置 Qwen2-7B/LLaMA-3-8B/ChatGLM3-6B |
| 任务管理 | 选择基础模型或微调模型、创建、分页、状态筛选、进度条、详情、停止/删除 |
| 微调模型 | 版本连续(v1.0→v1.1)、lineage 溯源、部署/停止、复制 endpoint、删除 |
| 用户管理 | 手机号、邮箱、角色；管理员可见全部，普通用户仅可见自己 |

## 目录结构

```
LLM-manager/
├── backend/
│   ├── app/
│   │   ├── api/          # API 路由
│   │   ├── models/       # 数据模型
│   │   ├── services/     # 训练模拟器等
│   │   └── utils/        # JWT 等工具
│   ├── init_db.py
│   ├── run.py
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/          # API 封装
│   │   ├── layouts/
│   │   ├── router/
│   │   ├── stores/       # Pinia
│   │   ├── utils/        # axios 封装、拦截器
│   │   └── views/
│   └── package.json
└── README.md
```
