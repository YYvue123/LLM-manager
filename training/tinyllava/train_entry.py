"""Offline Factory training with immutable snapshots, DDP and verified native artifacts."""
import argparse
import gc
import json
import math
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    opts = parser.parse_args()
    spec = json.loads(opts.config.read_text())
    cfg_train = spec['training']
    from types import SimpleNamespace
    args = SimpleNamespace(source=Path(spec['source']), processor=Path(spec['processor']),
                           output=Path(spec['output']), gpu=spec['gpu'])
    rank=int(os.environ.get('RANK','0'))
    world_size=int(os.environ.get('WORLD_SIZE','1'))
    if rank==0 and args.output.exists():
        raise ValueError('Output directory already exists')
    ascend = spec.get('vendor') == 'ascend'
    if ascend:
        os.environ['ASCEND_RT_VISIBLE_DEVICES'] = ','.join(map(str, spec['runtime_gpus']))
    else:
        os.environ['CUDA_VISIBLE_DEVICES'] = ','.join(map(str,spec.get('gpus',[args.gpu])))
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ['WANDB_DISABLED'] = 'true'
    os.environ.setdefault('TOKENIZERS_PARALLELISM', 'false')

    import torch
    if ascend:
        import torch_npu
        if not torch.npu.is_available():
            raise RuntimeError('TorchNPU cannot access the allocated Ascend devices')
    accelerator = torch.npu if ascend else torch.cuda
    local_rank = int(os.environ.get('LOCAL_RANK', '0'))
    device = torch.device('npu' if ascend else 'cuda', local_rank)
    if ascend:
        accelerator.set_device(device)
    if world_size > 1:
        if not ascend:
            accelerator.set_device(local_rank)
        torch.distributed.init_process_group(backend='hccl' if ascend else 'nccl')
    def barrier():
        if world_size > 1: torch.distributed.barrier()
    from PIL import Image
    from transformers import TrainerCallback, EarlyStoppingCallback, set_seed
    from tinyllava.model import TinyLlavaConfig, TinyLlavaForConditionalGeneration
    from tinyllava.training_recipe import TrainingRecipeFactory
    from tinyllava.utils.arguments import DataArguments, TrainingArguments
    from tinyllava.data.dataset import make_supervised_data_module
    from tinyllava.data.text_preprocess import TextPreprocess
    from tinyllava.train.tinyllava_trainer import LLaVATrainer

    set_seed(cfg_train["seed"])
    if rank==0: args.output.mkdir(parents=True)
    barrier()
    source = args.source.resolve()
    output = args.output.resolve()
    cfg = json.loads((source / 'config.json').read_text())
    if cfg.get('text_config', {}).get('model_type') != 'qwen2':
        raise ValueError('P1 currently supports TinyLLaVA Qwen2 only')
    if cfg.get('vision_config', {}).get('model_type') != 'siglip_vision_model':
        raise ValueError('P1 currently supports SigLIP only')
    components = output / 'components'
    llm_assets = components / 'qwen2'
    vision_assets = components / 'siglip'
    if rank==0:
        llm_assets.mkdir(parents=True)
        vision_assets.mkdir(parents=True)
        (llm_assets / 'config.json').write_text(json.dumps(cfg['text_config']))
        (vision_assets / 'config.json').write_text(json.dumps(cfg['vision_config']))
        processor = json.loads(args.processor.read_text())
        processor = processor.get('image_processor', processor)
        (vision_assets / 'preprocessor_config.json').write_text(json.dumps(processor))
    barrier()
    cfg.update(llm_model_name_or_path=str(llm_assets),
               vision_model_name_or_path=str(vision_assets),
               tokenizer_name_or_path=str(source), tokenizer_model_max_length=cfg_train['model_max_length'])
    native_config = TinyLlavaConfig(**cfg)
    quantized=cfg_train['training_recipe']=='qlora_int8'
    load_options={}
    if quantized:
        from transformers import BitsAndBytesConfig
        load_options=dict(quantization_config=BitsAndBytesConfig(load_in_8bit=True,
            llm_int8_skip_modules=['vision_tower','connector','lm_head']),device_map={'':int(os.environ.get('LOCAL_RANK','0'))})
    model = TinyLlavaForConditionalGeneration.from_pretrained(
        source, config=native_config, torch_dtype=torch.bfloat16,
        local_files_only=True, low_cpu_mem_usage=True, **load_options)
    if quantized:
        from peft import prepare_model_for_kbit_training
        model=prepare_model_for_kbit_training(model,use_gradient_checkpointing=False)
        model.vision_tower.to(torch.bfloat16)
        model.connector.to(torch.bfloat16)
    quantized_module_count=0
    if quantized:
        import bitsandbytes as bnb
        quantized_module_count=sum(isinstance(module,bnb.nn.Linear8bitLt) for module in model.modules())
        if not quantized_module_count: raise RuntimeError('QLoRA did not load any int8 linear modules')
    tokenizer = model.tokenizer
    tokenizer.model_max_length = cfg_train['model_max_length']

    image_dir = Path(spec['dataset_dir'])
    data_path = image_dir / 'train.json'
    import sys
    backend = str(Path(__file__).resolve().parents[2] / 'backend')
    if backend not in sys.path:
        sys.path.insert(0, backend)
    from app.services.tinyllava_data import normalize_unpacked_dataset
    samples = normalize_unpacked_dataset(image_dir)
    for sample in samples:
        if 'image' not in sample:
            continue
        with Image.open(image_dir / sample['image']) as im:
            if im.width * im.height > 40_000_000:
                raise ValueError('Image exceeds 40 million pixels')
            im.verify()
    data_args = DataArguments(data_path=str(data_path), image_folder=str(image_dir),
                              is_multimodal=True, conv_version=cfg_train.get('conv_version','qwen2_base'),
                              image_aspect_ratio='square')
    data_args.image_processor = model.vision_tower._image_processor
    data = make_supervised_data_module(tokenizer, data_args)
    if any(int((data['train_dataset'][i]['labels'] != -100).sum()) == 0
           for i in range(len(samples))):
        raise RuntimeError('A sample has no supervised answer tokens')

    if spec.get('validation_dir'):
        from copy import copy
        from tinyllava.data.dataset import LazySupervisedDataset
        normalize_unpacked_dataset(spec['validation_dir'])
        val_args = copy(data_args)
        val_args.image_folder = spec['validation_dir']
        val_args.data_path = str(Path(spec['validation_dir'])/'train.json')
        data['eval_dataset'] = LazySupervisedDataset(val_args.data_path,tokenizer,val_args)
        if any(int((data['eval_dataset'][i]['labels'] != -100).sum()) == 0 for i in range(len(data['eval_dataset']))):
            raise ValueError('Validation sample has no supervised tokens')

    training_args = TrainingArguments(
        output_dir=str(output / 'adapter'), pretrained_model_path=str(source),
        training_recipe=cfg_train['training_recipe'], tune_type_llm=cfg_train['tune_type_llm'],
        tune_type_vision_tower=cfg_train['tune_type_vision_tower'], tune_type_connector=cfg_train['tune_type_connector'],
        lora_r=cfg_train['lora_r'], lora_alpha=cfg_train['lora_alpha'], lora_dropout=cfg_train['lora_dropout'], lora_bias=cfg_train['lora_bias'],
        bits=8 if quantized else 16, optim=cfg_train['optim'], bf16=cfg_train['bf16'], fp16=cfg_train['fp16'], per_device_train_batch_size=cfg_train['per_device_train_batch_size'],
        gradient_accumulation_steps=cfg_train["gradient_accumulation_steps"],
        max_steps=cfg_train["max_steps"], num_train_epochs=cfg_train["num_train_epochs"],
        learning_rate=cfg_train["learning_rate"], warmup_ratio=cfg_train["warmup_ratio"],
        weight_decay=cfg_train["weight_decay"], lr_scheduler_type=cfg_train["lr_scheduler_type"], logging_steps=1,
        save_strategy=cfg_train['save_strategy'], save_steps=cfg_train['save_steps'], save_total_limit=cfg_train['save_total_limit'],
        evaluation_strategy=cfg_train['evaluation_strategy'], eval_steps=cfg_train['eval_steps'],
        per_device_eval_batch_size=cfg_train['per_device_eval_batch_size'],
        load_best_model_at_end=cfg_train['load_best_model_at_end'], metric_for_best_model='eval_loss', greater_is_better=False, report_to=[],
        gradient_checkpointing=cfg_train['gradient_checkpointing'], gradient_checkpointing_kwargs={"use_reentrant": False},
        ddp_find_unused_parameters=False, dataloader_num_workers=0,
        remove_unused_columns=False, seed=cfg_train["seed"])
    if ascend and training_args.device.type != 'npu':
        raise RuntimeError('Transformers and Accelerate did not select the Ascend device')
    from tinyllava.utils import logger_setting
    logger_setting(str(output / 'adapter'))
    recipe = TrainingRecipeFactory(cfg_train['training_recipe'])(training_args)
    model = recipe(model)
    model.config.use_cache = False
    tracked_name, tracked_parameter = next((n, p) for n, p in model.named_parameters()
                                           if p.requires_grad and ('lora_B' in n if cfg_train['training_recipe'] in ('lora','qlora_int8') else p.ndim > 1))
    before = tracked_parameter.detach().flatten()[:65536].float().cpu().clone()
    losses = []

    def restore_trainable(checkpoint):
        path=Path(checkpoint)/'trainable_non_lora.bin'
        if path.is_file():
            state=torch.load(path,map_location='cpu')
            model.load_state_dict(state,strict=False)

    class Events(TrainerCallback):
        def on_save(self,args,state,control,**kwargs):
            if state.is_world_process_zero:
                checkpoint=Path(args.output_dir)/f'checkpoint-{state.global_step}'
                torch.save({n:p.detach().cpu() for n,p in model.named_parameters()
                            if p.requires_grad and 'lora_' not in n}, checkpoint/'trainable_non_lora.bin')
                (checkpoint/'platform_checkpoint.json').write_text(json.dumps({
                    'version':1,'step':state.global_step,'world_size':args.world_size,
                    'dataset_sha256':spec['dataset_sha256']}))
        def on_train_end(self,args,state,control,**kwargs):
            if args.load_best_model_at_end and state.best_model_checkpoint:
                restore_trainable(state.best_model_checkpoint)
            if state.is_world_process_zero:
                with (output/'events.jsonl').open('a') as stream:
                    stream.write(json.dumps({'step':state.global_step,'total_steps':state.max_steps,
                        'best_checkpoint_step':int(state.best_model_checkpoint.rsplit('-',1)[1]) if state.best_model_checkpoint else None,
                        'best_metric':state.best_metric})+'\n')
        def on_log(self, args, state, control, logs=None, **kwargs):
            if state.is_world_process_zero:
                event = {'step': state.global_step, 'total_steps': state.max_steps, **(logs or {})}
                if 'loss' in event:
                    if not math.isfinite(event['loss']):
                        raise RuntimeError('Non-finite training loss')
                    losses.append(event['loss'])
                with (output / 'events.jsonl').open('a') as stream:
                    stream.write(json.dumps(event) + '\n')

    trainer = LLaVATrainer(model=model, tokenizer=tokenizer, args=training_args,
                          callbacks=[Events()] + ([EarlyStoppingCallback(early_stopping_patience=cfg_train['early_stopping_patience'],early_stopping_threshold=cfg_train.get('early_stopping_threshold',0.))] if cfg_train['early_stopping_patience'] else []), **data)
    if spec.get("resume_from_checkpoint"):
        restore_trainable(spec["resume_from_checkpoint"])
    trainer.train(resume_from_checkpoint=spec.get("resume_from_checkpoint"))
    global_step=trainer.state.global_step
    # Intermediate saves only fire at save_steps. Short runs (e.g. continued
    # finetune on a tiny set) often finish before the first interval, so always
    # materialize a final checkpoint-* the platform can list and download.
    final_ckpt = Path(training_args.output_dir) / f'checkpoint-{global_step}'
    if training_args.should_save and global_step > 0 and not final_ckpt.is_dir():
        trainer._save_checkpoint(model, trial=None)
    barrier()
    if rank != 0:
        barrier()
        torch.distributed.destroy_process_group()
        return
    delta = float((tracked_parameter.detach().flatten()[:65536].float().cpu() - before).abs().max())
    if delta <= 0 or not losses:
        raise RuntimeError('Training did not update the observed LoRA weight')
    with (output / 'events.jsonl').open('a') as stream:
        stream.write(json.dumps({'stage': 'finalizing'}) + '\n')
    if quantized:
        from peft import PeftModel
        adapter_dir=output/'adapter'
        model.save_pretrained(adapter_dir)
        trained_state={n:p.detach().cpu() for n,p in model.named_parameters() if p.requires_grad and 'lora_' not in n}
        torch.save(trained_state,adapter_dir/'trainable_non_lora.bin')
        del trainer, model, tracked_parameter
        gc.collect(); accelerator.empty_cache()
        clean_config=native_config.to_dict(); clean_config.pop('quantization_config',None)
        model=TinyLlavaForConditionalGeneration.from_pretrained(source,config=TinyLlavaConfig(**clean_config),
            torch_dtype=torch.bfloat16,local_files_only=True,low_cpu_mem_usage=True).to(device)
        model=PeftModel.from_pretrained(model,adapter_dir)
        model.load_state_dict(trained_state,strict=False)
        merged=model.merge_and_unload()
        trainer=None; tracked_parameter=None
    else:
        recipe.save(model, trainer)
        merged = model.merge_and_unload() if cfg_train['training_recipe']=='lora' else model
    merged.eval()
    merged.gradient_checkpointing_disable()
    merged.config.use_cache = True
    merged_dir = output / 'merged'
    merged_dir.mkdir()
    tokenizer.save_pretrained(merged_dir)
    merged.config.tokenizer_name_or_path = str(merged_dir)
    merged.save_pretrained(merged_dir, safe_serialization=True)
    data_args.image_processor.save_pretrained(merged_dir)

    query = [samples[0]['conversations'][0], {'from': 'gpt', 'value': ''}]
    preprocessor = TextPreprocess(tokenizer, 'qwen2_base')
    encoded = preprocessor(query, mode='eval')
    # An empty answer still gets EOS from the training template; generation
    # must start before that EOS rather than continue with the next user turn.
    encoded['prompt'] = encoded['prompt'].removesuffix(tokenizer.eos_token)
    ids = preprocessor.template.tokenizer_image_token(
        encoded['prompt'], tokenizer, return_tensors='pt').unsqueeze(0).to(device)
    pixels = None
    if samples[0].get('image'):
        pixels = data_args.image_processor(Image.open(image_dir / samples[0]['image']),
                                            return_tensors='pt')['pixel_values'].to(device).bfloat16()
    with torch.no_grad():
        result_before = merged.generate(inputs=ids, images=pixels,
                                         max_new_tokens=24, do_sample=False)
    expected_ids = result_before.cpu().tolist()
    del trainer, model, merged, tracked_parameter
    gc.collect()
    accelerator.empty_cache()
    reloaded = TinyLlavaForConditionalGeneration.from_pretrained(
        merged_dir, torch_dtype=torch.bfloat16, local_files_only=True).to(device).eval()
    with torch.no_grad():
        result_after = reloaded.generate(inputs=ids, images=pixels,
                                         max_new_tokens=24, do_sample=False)
    actual_ids = result_after.cpu().tolist()
    if actual_ids != expected_ids:
        raise RuntimeError('Greedy generation changed after saving/reloading')
    report = {'status': 'passed', 'dataset': str(data_path), 'sample_count': len(samples),
              'source': str(source), 'steps': len(losses), 'global_step':global_step,
              'world_size':world_size,'gpus':spec.get('gpus',[args.gpu]),
              'quantized_module_count':quantized_module_count,
              'language_parameters': sum(p.numel() for p in reloaded.language_model.parameters()),
              'losses': losses, 'tracked_parameter': tracked_name, 'max_weight_delta': delta,
              'native_reload_matches': True,
              'native_generation_ids': actual_ids, 'native_prompt': encoded['prompt'],
              'native_generation': tokenizer.decode(result_after[0], skip_special_tokens=True),
              'merged_path': str(merged_dir), 'gpu': args.gpu,
              'max_gpu_memory_bytes': accelerator.max_memory_allocated()}
    (output / 'report.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    barrier()
    if torch.distributed.is_initialized(): torch.distributed.destroy_process_group()


if __name__ == '__main__':
    main()
