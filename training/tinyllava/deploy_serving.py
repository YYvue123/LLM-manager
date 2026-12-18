"""Launch one verified serving artifact with all per-model caches on the data disk."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys


def _ensure_loaded(runner, base_url: str, uid: str, timeout_seconds: int = 300) -> None:
    if uid in runner.loaded_model_uids(base_url):
        return
    runner.wait_model_loaded(base_url, uid, timeout_seconds)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--runtime-root',type=Path,required=True)
    parser.add_argument('--serving-user',required=True)
    args=parser.parse_args()
    config=json.loads(args.config.read_text())
    if len(config['models'])!=1:
        raise ValueError('One artifact per deployment request is required')
    model=config['models'][0]
    uid=model['model_uid']
    if not __import__('re').fullmatch(r'tinyllava-qwen2-task-\d+-run-\d+',uid):
        raise ValueError('Invalid training artifact UID')
    # Use the already installed and verified runner helpers, without modifying it.
    runner_path=Path(os.environ.get('HXPROJECT_ROOT', '/data/HxProject'))/'Tinyllava_vllm/run/deploy_multi_models.py'
    spec=importlib.util.spec_from_file_location('existing_runner',runner_path)
    runner=importlib.util.module_from_spec(spec); spec.loader.exec_module(runner)
    env=runner.local_env(config)
    base_url=runner.endpoint(config)
    if not runner.is_server_ready(base_url):
        raise RuntimeError('Xinference service is not ready')
    if uid in runner.loaded_model_uids(base_url):
        print('Already loaded:',uid); return
    from patch_serving_template import apply_patch
    apply_patch(args.runtime_root.parent/'compatibility-backups')
    runner.register_models(config,env)
    cache=args.runtime_root/uid; cache.mkdir(parents=True,exist_ok=True)
    envs={}
    for key in ('TMPDIR','HF_HOME','FLASHINFER_WORKSPACE_BASE','VLLM_CACHE_ROOT','TORCHINDUCTOR_CACHE_DIR','XDG_CACHE_HOME'):
        path=cache/key.lower(); path.mkdir(exist_ok=True); envs[key]=str(path)
    # Unix-domain socket paths are limited to 107 bytes; keep TMPDIR short.
    short_tmp=args.runtime_root.parent/'tmp'/('m'+uid.split('-task-')[1].replace('-run-','r'))
    short_tmp.mkdir(parents=True,exist_ok=True)
    envs['TMPDIR']=str(short_tmp)
    envs.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
    if args.serving_user:
        subprocess.run(['/usr/bin/setfacl','-m',f'u:{args.serving_user}:x',str(args.runtime_root)],check=True)
        # Only change directories owned by this launcher. Runtime descendants
        # belong to the inference account and already have its required access.
        for path in [cache, *[cache/key.lower() for key in ('TMPDIR','HF_HOME','FLASHINFER_WORKSPACE_BASE','VLLM_CACHE_ROOT','TORCHINDUCTOR_CACHE_DIR','XDG_CACHE_HOME')]]:
            subprocess.run(['/usr/bin/setfacl','-m',f'u:{args.serving_user}:rwx',str(path)],check=True)
        subprocess.run(['/usr/bin/setfacl','-m',f'u:{args.serving_user}:rwx',str(short_tmp)],check=True)
    from xinference.client import RESTfulClient
    client=RESTfulClient(base_url)
    launch_error=None
    try:
        # wait_ready=True 会把 vLLM Engine core 的瞬时误报当成失败，但副本随后仍会 READY。
        client.launch_model(model_name=model['model_name'],model_uid=uid,
            model_type='LLM',model_engine='vLLM',model_format='pytorch',
            model_size_in_billions=model['size_in_billions'],quantization='none',n_gpu=1,
            gpu_idx=[int(model['gpu_idx'])],trust_remote_code=False,
            model_path=model['model_path'],enable_virtual_env=False,
            envs=envs,wait_ready=False,max_model_len=model['context_length'],
            gpu_memory_utilization=model['gpu_memory_utilization'],
            limit_mm_per_prompt={'image':1},enforce_eager=True,
            **(model.get('vllm_args') or {}))
    except Exception as exc:
        launch_error=exc
        print(f'launch_model reported {type(exc).__name__}: {exc}', file=sys.stderr)
    try:
        _ensure_loaded(runner, base_url, uid, 300)
    except Exception as wait_error:
        try:
            client.terminate_model(uid)
        except Exception as term_exc:
            print(f'terminate_model after launch failure: {type(term_exc).__name__}: {term_exc}', file=sys.stderr)
        if launch_error is not None:
            raise launch_error
        raise wait_error
    print(json.dumps({'model_uid':uid,'model_path':model['model_path'],'status':'loaded'}))

if __name__=='__main__': main()
