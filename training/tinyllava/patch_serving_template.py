"""Align only newly trained TinyLLaVA UIDs with their qwen2_base prompt template."""
import ast
import importlib.util
from pathlib import Path

MARKER = '# LLM-manager trained TinyLLaVA qwen2_base template'

def apply_patch(backup_dir=None):
    package=Path(importlib.util.find_spec('xinference').origin).parent
    target=package/'model/llm/vllm/core.py'
    text=target.read_text()
    if MARKER in text:
        return
    old='        inputs: Dict[str, Any] = {"prompt": "".join(prompt_parts)}\n'
    if text.count(old)!=1 or 'def _tinyllava_build_inputs' not in text:
        raise RuntimeError('Installed Xinference adapter differs from the validated version')
    new=old+r'''        # LLM-manager trained TinyLLaVA qwen2_base template
        if self.model_uid.startswith("tinyllava-qwen2-task-"):
            inputs["prompt"] = (
                "A chat between a curious user and an artificial intelligence assistant. "
                "The assistant gives helpful, detailed, and polite answers to the user's questions. "
                + inputs["prompt"] + " "
            )
'''
    patched=text.replace(old,new)
    ast.parse(patched)
    backup_dir=Path(backup_dir or '/data/HxProject/training/platform/compatibility-backups')
    backup_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
    backup=backup_dir/'xinference-core-before-training-template.py'
    if not backup.exists():
        backup.write_text(text)
        backup.chmod(0o600)
    target.write_text(patched)
    print('Applied qwen2_base template for newly trained model UIDs')

if __name__=='__main__': apply_patch()
