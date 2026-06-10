"""权限加载：从配置文件 + 前端扫描结果自动合并"""
import json
from pathlib import Path

# action 展示名映射（用于自动发现的权限）
ACTION_NAMES = {
    "list": "列表",
    "view": "详情",
    "view_mine": "我的",
    "create": "创建",
    "edit": "编辑",
    "delete": "删除",
    "deploy": "部署",
    "undeploy": "停止部署",
    "inference": "推理测试",
    "download": "下载",
    "stop": "停止",
    "evaluate": "模型评估",
    "comparative_eval": "对比评估",
    "eval_review": "评估人工评审",
    "edit": "编辑",
}

# resource 展示名映射
RESOURCE_NAMES = {
    "dashboard": "仪表盘",
    "dataset": "数据集",
    "base_model": "基础模型",
    "task": "任务",
    "model": "微调模型",
    "user": "用户",
    "notification": "通知",
    "role": "角色权限",
    "system_monitor": "系统监控",
    "audit": "操作审计",
    "experiment": "实验分组",
    "task_template": "任务模板",
    "capability": "能力分类",
    "scenario": "业务场景",
    "schedule": "模型调度",
    "compute_node": "算力节点",
    "prompt_template": "提示词模板",
}


def _base_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def load_all_permissions() -> list[tuple[str, str, str]]:
    """
    加载全部权限：(resource, action, name)
    合并 permissions.json + permissions.discovered.json
    """
    base = _base_dir()
    result_map = {}  # code -> (resource, action, name)

    # 1. 从 permissions.json 加载（主配置）
    config_path = base / "permissions.json"
    if config_path.exists():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
            for p in data.get("permissions", []):
                r, a, n = p.get("resource"), p.get("action"), p.get("name")
                if r and a:
                    code = f"{r}:{a}"
                    result_map[code] = (r, a, n or _auto_name(r, a))
        except Exception:
            pass

    # 2. 从 permissions.discovered.json 合并（前端扫描）
    discovered_path = base / "permissions.discovered.json"
    if discovered_path.exists():
        try:
            codes = json.loads(discovered_path.read_text(encoding="utf-8"))
            if isinstance(codes, list):
                for code in codes:
                    if isinstance(code, str) and ":" in code and code not in result_map:
                        r, _, a = code.partition(":")
                        result_map[code] = (r, a, _auto_name(r, a))
        except Exception:
            pass

    return [(r, a, n) for _, (r, a, n) in sorted(result_map.items())]


def _auto_name(resource: str, action: str) -> str:
    rn = RESOURCE_NAMES.get(resource, resource)
    an = ACTION_NAMES.get(action, action)
    return f"{rn}{an}"
