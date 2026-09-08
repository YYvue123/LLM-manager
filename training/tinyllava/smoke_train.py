"""P0: real, offline LoRA training on synthetic images; never a quality benchmark."""
import argparse
import gc
import json
import math
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--processor', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--steps', type=int, default=10)
    parser.add_argument('--gpu', type=int, default=0)
    args = parser.parse_args()
    if not 1 <= args.steps <= 50:
        parser.error('steps must be between 1 and 50 for the smoke test')
    if args.output.exists():
        parser.error('output must be a new directory; prior results are never overwritten')
    os.environ['CUDA_VISIBLE_DEVICES'] = str(args.gpu)
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ['WANDB_DISABLED'] = 'true'
    os.environ.setdefault('TOKENIZERS_PARALLELISM', 'false')

    import torch
    from PIL import Image
    from transformers import TrainerCallback, set_seed
    from tinyllava.model import TinyLlavaConfig, TinyLlavaForConditionalGeneration
    from tinyllava.training_recipe import TrainingRecipeFactory
    from tinyllava.utils.arguments import DataArguments, TrainingArguments
    from tinyllava.data.dataset import make_supervised_data_module
    from tinyllava.data.text_preprocess import TextPreprocess
    from tinyllava.train.tinyllava_trainer import LLaVATrainer

    set_seed(42)
    args.output.mkdir(parents=True)
    source = args.source.resolve()
    output = args.output.resolve()
    cfg = json.loads((source / 'config.json').read_text())
    if cfg.get('text_config', {}).get('model_type') != 'qwen2':
        raise ValueError('P0 currently validates TinyLLaVA Qwen2 only')
    if cfg.get('vision_config', {}).get('model_type') != 'siglip_vision_model':
        raise ValueError('P0 currently validates SigLIP only')
    components = output / 'components'
    llm_assets = components / 'qwen2'
    vision_assets = components / 'siglip'
    llm_assets.mkdir(parents=True)
    vision_assets.mkdir(parents=True)
    (llm_assets / 'config.json').write_text(json.dumps(cfg['text_config']))
    (vision_assets / 'config.json').write_text(json.dumps(cfg['vision_config']))
    processor = json.loads(args.processor.read_text())
    processor = processor.get('image_processor', processor)
    (vision_assets / 'preprocessor_config.json').write_text(json.dumps(processor))
    cfg.update(llm_model_name_or_path=str(llm_assets),
               vision_model_name_or_path=str(vision_assets),
               tokenizer_name_or_path=str(source), tokenizer_model_max_length=1024)
    native_config = TinyLlavaConfig(**cfg)
    model = TinyLlavaForConditionalGeneration.from_pretrained(
        source, config=native_config, torch_dtype=torch.bfloat16,
        local_files_only=True, low_cpu_mem_usage=True)
    tokenizer = model.tokenizer
    tokenizer.model_max_length = 1024

    samples = []
    colors = [('red', (255, 0, 0)), ('green', (0, 255, 0)),
              ('blue', (0, 0, 255)), ('yellow', (255, 255, 0))]
    image_dir = output / 'dataset'
    image_dir.mkdir()
    for index in range(20):
        name, rgb = colors[index % len(colors)]
        Image.new('RGB', (384, 384), rgb).save(image_dir / f'{index}.png')
        samples.append({'id': f'synthetic-{index}', 'image': f'{index}.png',
                        'conversations': [
                            {'from': 'human', 'value': '<image>\nWhat color is this image?'},
                            {'from': 'gpt', 'value': f'The image is {name}.'}]})
    data_path = image_dir / 'train.json'
    data_path.write_text(json.dumps(samples))
    data_args = DataArguments(data_path=str(data_path), image_folder=str(image_dir),
                              is_multimodal=True, conv_version='qwen2_base',
                              image_aspect_ratio='square')
    data_args.image_processor = model.vision_tower._image_processor
    data = make_supervised_data_module(tokenizer, data_args)
    if any(int((data['train_dataset'][i]['labels'] != -100).sum()) == 0
           for i in range(len(samples))):
        raise RuntimeError('A sample has no supervised answer tokens')

    training_args = TrainingArguments(
        output_dir=str(output / 'adapter'), pretrained_model_path=str(source),
        training_recipe='lora', tune_type_llm='lora',
        tune_type_vision_tower='frozen', tune_type_connector='full',
        lora_r=8, lora_alpha=16, lora_dropout=0.05,
        bf16=True, fp16=False, per_device_train_batch_size=1,
        gradient_accumulation_steps=1, max_steps=args.steps,
        learning_rate=1e-4, warmup_ratio=0, logging_steps=1,
        save_strategy='steps', save_steps=5, save_total_limit=2,
        evaluation_strategy='no', report_to=[],
        gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant": False},
        ddp_find_unused_parameters=False, dataloader_num_workers=0,
        remove_unused_columns=False, seed=42)
    from tinyllava.utils import logger_setting
    logger_setting(str(output / 'adapter'))
    recipe = TrainingRecipeFactory('lora')(training_args)
    model = recipe(model)
    model.config.use_cache = False
    tracked_name, tracked_parameter = next((n, p) for n, p in model.named_parameters()
                                           if 'lora_B' in n and p.requires_grad)
    before = tracked_parameter.detach().float().cpu().clone()
    losses = []

    class Events(TrainerCallback):
        def on_log(self, args, state, control, logs=None, **kwargs):
            if state.is_world_process_zero:
                event = {'step': state.global_step, **(logs or {})}
                if 'loss' in event:
                    if not math.isfinite(event['loss']):
                        raise RuntimeError('Non-finite training loss')
                    losses.append(event['loss'])
                with (output / 'events.jsonl').open('a') as stream:
                    stream.write(json.dumps(event) + '\n')

    trainer = LLaVATrainer(model=model, tokenizer=tokenizer, args=training_args,
                          callbacks=[Events()], **data)
    trainer.train()
    delta = float((tracked_parameter.detach().float().cpu() - before).abs().max())
    if delta <= 0 or not losses:
        raise RuntimeError('Training did not update the observed LoRA weight')
    recipe.save(model, trainer)
    merged = model.merge_and_unload()
    merged.eval()
    merged.gradient_checkpointing_disable()
    merged.config.use_cache = True
    merged_dir = output / 'merged'
    merged_dir.mkdir()
    tokenizer.save_pretrained(merged_dir)
    merged.config.tokenizer_name_or_path = str(merged_dir)
    merged.save_pretrained(merged_dir, safe_serialization=True)
    data_args.image_processor.save_pretrained(merged_dir)

    query = [{'from': 'human', 'value': '<image>\nWhat color is this image?'},
             {'from': 'gpt', 'value': ''}]
    preprocessor = TextPreprocess(tokenizer, 'qwen2_base')
    encoded = preprocessor(query, mode='eval')
    # An empty answer still gets EOS from the training template; generation
    # must start before that EOS rather than continue with the next user turn.
    encoded['prompt'] = encoded['prompt'].removesuffix(tokenizer.eos_token)
    ids = preprocessor.template.tokenizer_image_token(
        encoded['prompt'], tokenizer, return_tensors='pt').unsqueeze(0).cuda()
    pixels = data_args.image_processor(Image.open(image_dir / '0.png'),
                                        return_tensors='pt')['pixel_values'].cuda().bfloat16()
    with torch.no_grad():
        result_before = merged.generate(inputs=ids, images=pixels,
                                         max_new_tokens=24, do_sample=False)
    expected_ids = result_before.cpu().tolist()
    del trainer, model, merged, tracked_parameter
    gc.collect()
    torch.cuda.empty_cache()
    reloaded = TinyLlavaForConditionalGeneration.from_pretrained(
        merged_dir, torch_dtype=torch.bfloat16, local_files_only=True).cuda().eval()
    with torch.no_grad():
        result_after = reloaded.generate(inputs=ids, images=pixels,
                                         max_new_tokens=24, do_sample=False)
    actual_ids = result_after.cpu().tolist()
    if actual_ids != expected_ids:
        raise RuntimeError('Greedy generation changed after saving/reloading')
    report = {'status': 'passed', 'dataset': 'synthetic color images; not business evaluation',
              'source': str(source), 'steps': args.steps,
              'losses': losses, 'tracked_parameter': tracked_name, 'max_weight_delta': delta,
              'native_reload_matches': True,
              'native_generation_ids': actual_ids, 'native_prompt': encoded['prompt'],
              'native_generation': tokenizer.decode(result_after[0], skip_special_tokens=True),
              'merged_path': str(merged_dir), 'gpu': args.gpu,
              'max_gpu_memory_bytes': torch.cuda.max_memory_allocated()}
    (output / 'report.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
