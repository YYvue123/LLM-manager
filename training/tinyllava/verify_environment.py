"""Verify installed dependencies and FlashAttention gradients on every visible GPU."""
import json
import subprocess
import torch
import flash_attn
import deepspeed
import tinyllava
from flash_attn import flash_attn_func

subprocess.run([__import__('sys').executable, '-m', 'pip', 'check'], check=True)
assert torch.cuda.is_available(), 'CUDA is unavailable'
devices = []
for device in range(torch.cuda.device_count()):
    q = torch.randn(1, 64, 4, 32, device=f'cuda:{device}', dtype=torch.bfloat16, requires_grad=True)
    y = flash_attn_func(q, q, q, causal=True)
    y.float().sum().backward()
    torch.cuda.synchronize(device)
    assert torch.isfinite(q.grad).all(), f'Non-finite gradients on GPU {device}'
    devices.append({'index': device, 'name': torch.cuda.get_device_name(device), 'passed': True})
print(json.dumps({'torch': torch.__version__, 'cuda_runtime': torch.version.cuda,
                  'flash_attention': flash_attn.__version__, 'deepspeed': deepspeed.__version__,
                  'factory': tinyllava.__file__, 'gpus': devices}, indent=2))
