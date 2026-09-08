"""Independently verify every tensor in the Qwen/SigLIP name-only conversion."""
from pathlib import Path
from safetensors import safe_open
import torch


def serving_key(key):
    for old,new in (('connector._connector.0.','multi_modal_projector.linear_1.'),
                    ('connector._connector.2.','multi_modal_projector.linear_2.'),
                    ('vision_tower._vision_tower.','vision_tower.')):
        if key.startswith(old): return new+key[len(old):]
    return key


def verify_weights(native, serving):
    native,serving=Path(native),Path(serving)
    def inventory(folder):
        result={}
        for shard in sorted(folder.glob('*.safetensors')):
            with safe_open(shard,framework='pt',device='cpu') as data:
                for key in data.keys():
                    if key in result: raise ValueError('Duplicate tensor '+key)
                    result[key]=shard
        if not result: raise ValueError('No checkpoint tensors')
        return result
    source=inventory(native); target=inventory(serving)
    mapped=[serving_key(key) for key in source]
    if len(set(mapped))!=len(mapped) or set(mapped)!=set(target):
        raise ValueError('Converted checkpoint tensor names differ from expected mapping')
    for key,shard in source.items():
        converted=serving_key(key)
        with safe_open(shard,framework='pt',device='cpu') as left, safe_open(target[converted],framework='pt',device='cpu') as right:
            a=left.get_tensor(key); b=right.get_tensor(converted)
            if a.dtype!=b.dtype or a.shape!=b.shape or not torch.equal(a,b):
                raise ValueError('Converted tensor differs: '+key)
    return {'tensor_count':len(source),'all_tensors_exact':True}
