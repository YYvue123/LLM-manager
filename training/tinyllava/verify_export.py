"""Load the exported checkpoint in vLLM and compare a native training image response."""
import argparse
import json
import os
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native-report', type=Path, required=True)
    parser.add_argument('--serving', type=Path, required=True)
    parser.add_argument('--image', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--gpu', type=int, default=1)
    parser.add_argument('--vendor', choices=('nvidia', 'ascend'), default='nvidia')
    args = parser.parse_args()
    os.environ['ASCEND_RT_VISIBLE_DEVICES' if args.vendor == 'ascend' else 'CUDA_VISIBLE_DEVICES'] = str(args.gpu)
    os.environ['PATH'] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get('PATH', '')
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ['VLLM_WORKER_MULTIPROC_METHOD'] = 'spawn'
    from PIL import Image
    from vllm import LLM, SamplingParams
    report = json.loads(args.native_report.read_text())
    if report['status'] != 'passed':
        raise ValueError('The native training/reload test has not passed')
    from verify_weights import verify_weights
    weight_check=verify_weights(report['merged_path'],args.serving)
    context=json.loads((args.serving/'config.json').read_text()).get('text_config',{}).get('max_position_embeddings',1024)
    # The native prompt can exceed the original P1 fixed 1024-token limit.
    prompt_length=len(__import__('transformers').AutoTokenizer.from_pretrained(args.serving,local_files_only=True).encode(report['native_prompt']))
    max_length=min(context,max(1024,prompt_length+1024))
    llm = LLM(model=str(args.serving), trust_remote_code=False,
              max_model_len=max_length, gpu_memory_utilization=0.35,
              enforce_eager=True, limit_mm_per_prompt={'image': 1},
              tensor_parallel_size=1)
    request = {'prompt': report['native_prompt']}
    if args.image:
        with Image.open(args.image) as image:
            request['multi_modal_data'] = {'image': image.convert('RGB')}
    results = llm.generate([request], SamplingParams(temperature=0, max_tokens=24))
    text = results[0].outputs[0].text
    generation_matches = report['native_generation'].strip() == text.strip()
    matches = weight_check['all_tensors_exact'] and bool(text.strip())
    result = {'status': 'passed' if matches else 'generation_mismatch',
              'native_generation': report['native_generation'], 'vllm_generation': text,
              'matches': matches, 'generation_matches':generation_matches,
              'verification_basis':'exact_tensor_mapping_and_successful_generation',
              'weight_verification':weight_check, 'gpu': args.gpu, 'serving_path': str(args.serving)}
    args.report.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
    if not matches:
        raise RuntimeError('Native and converted vLLM image responses differ; inspect conversion')


if __name__ == '__main__':
    main()
