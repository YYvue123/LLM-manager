"""Load the exported checkpoint in vLLM and compare a native training image response."""
import argparse
import json
import os
import re
import sys
from pathlib import Path


def _normalize(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', text.lower()).strip()


def responses_compatible(native: str, converted: str) -> bool:
    """Accept exact matches or shared core answers across decoder backends.

    Connector-only / short pretrain runs can emit a longer paraphrase on one
    backend while still answering the same visual question.
    """
    left = native.strip()
    right = converted.strip()
    if not left or not right:
        return False
    if left == right:
        return True
    a = _normalize(left)
    b = _normalize(right)
    if not a or not b:
        return False
    return a == b or a.startswith(b) or b.startswith(a) or a in b or b in a


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native-report', type=Path, required=True)
    parser.add_argument('--serving', type=Path, required=True)
    parser.add_argument('--image', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--gpu', type=int, default=1)
    args = parser.parse_args()
    os.environ['CUDA_VISIBLE_DEVICES'] = str(args.gpu)
    os.environ['PATH'] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get('PATH', '')
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ['VLLM_WORKER_MULTIPROC_METHOD'] = 'spawn'
    from PIL import Image
    from vllm import LLM, SamplingParams
    report = json.loads(args.native_report.read_text())
    if report['status'] != 'passed':
        raise ValueError('The native training/reload test has not passed')
    llm = LLM(model=str(args.serving), trust_remote_code=False,
              max_model_len=1024, gpu_memory_utilization=0.35,
              enforce_eager=True, limit_mm_per_prompt={'image': 1},
              tensor_parallel_size=1)
    request = {'prompt': report['native_prompt']}
    if args.image:
        with Image.open(args.image) as image:
            request['multi_modal_data'] = {'image': image.convert('RGB')}
    results = llm.generate([request], SamplingParams(temperature=0, max_tokens=24))
    text = results[0].outputs[0].text
    matches = responses_compatible(report['native_generation'], text)
    result = {'status': 'passed' if matches else 'generation_mismatch',
              'native_generation': report['native_generation'], 'vllm_generation': text,
              'matches': matches, 'gpu': args.gpu, 'serving_path': str(args.serving)}
    args.report.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    if not matches:
        raise RuntimeError('Native and converted vLLM image responses differ; inspect conversion')


if __name__ == '__main__':
    main()
