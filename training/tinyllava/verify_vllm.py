"""Load the exported checkpoint in vLLM and compare the P0 image response."""
import argparse
import json
import os
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--gpu', type=int, default=1)
    args = parser.parse_args()
    os.environ['CUDA_VISIBLE_DEVICES'] = str(args.gpu)
    os.environ['PATH'] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get('PATH', '')
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ['VLLM_WORKER_MULTIPROC_METHOD'] = 'spawn'
    from PIL import Image
    from vllm import LLM, SamplingParams
    report = json.loads((args.run / 'report.json').read_text())
    if report['status'] != 'passed':
        raise ValueError('The native training/reload test has not passed')
    llm = LLM(model=str(args.run / 'serving'), trust_remote_code=False,
              max_model_len=1024, gpu_memory_utilization=0.35,
              enforce_eager=True, limit_mm_per_prompt={'image': 1},
              tensor_parallel_size=1)
    with Image.open(args.run / 'dataset/0.png') as image:
        results = llm.generate([{'prompt': report['native_prompt'],
                                 'multi_modal_data': {'image': image.convert('RGB')}}],
                               SamplingParams(temperature=0, max_tokens=24))
    text = results[0].outputs[0].text
    matches = text.strip() == report['native_generation'].strip()
    result = {'status': 'passed' if matches else 'generation_mismatch',
              'native_generation': report['native_generation'], 'vllm_generation': text,
              'matches': matches, 'gpu': args.gpu, 'serving_path': str(args.run / 'serving')}
    (args.run / 'vllm-report.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    if not matches:
        raise RuntimeError('Native and converted vLLM image responses differ; inspect conversion')


if __name__ == '__main__':
    main()
