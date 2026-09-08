"""Convert a merged TinyLLaVA Qwen checkpoint using the existing serving adapter."""
import argparse
import importlib.util
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--converter', type=Path, default=Path(
        '/data/HxProject/Tinyllava_vllm/scripts/convert_tinyllava_qwen_to_vllm_llava.py'))
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    output = args.output.resolve()
    if output.exists():
        parser.error('output already exists; refusing to overwrite any model')
    if not (source / 'model.safetensors').exists() and not (source / 'model.safetensors.index.json').exists():
        parser.error('source must be an exported full model, not an adapter')
    if (source / 'adapter_config.json').exists():
        parser.error('merge the adapter before conversion')
    config = json.loads((source / 'config.json').read_text())
    if config.get('model_type') != 'tinyllava' or config.get('text_config', {}).get('model_type') != 'qwen2':
        parser.error('only the validated TinyLLaVA Qwen2 architecture is supported')
    spec = importlib.util.spec_from_file_location('tinyllava_serving_converter', args.converter)
    converter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(converter)
    output.mkdir(parents=True)
    # Call individual helpers; the legacy CLI deletes existing output directories.
    converter.copy_metadata_files(source, output)
    token_id = converter.save_tokenizer_and_processor(source, output, config)
    converter.write_config(source, output, token_id)
    converter.convert_weights(source, output)
    report = {'status': 'converted', 'source': str(source), 'serving_path': str(output),
              'image_token_id': token_id, 'converter': str(args.converter.resolve())}
    (output / 'conversion.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
