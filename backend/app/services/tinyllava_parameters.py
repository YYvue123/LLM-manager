"""Factory 1abc6ac parameters exposed by the platform runner, with strict validation."""
import math
GROUPS = {'basic': 'Factory 配方与训练模块', 'lr': '优化器与训练步数',
          'lora': 'LoRA 参数', 'eval_save': '验证与保存', 'advanced': '运行参数'}
# Values use upstream dataclass names; operational paths are resolved by the worker.
FIELDS = [
 ('training_recipe','训练配方','basic','lora',['lora','common','qlora_int8']),
 ('tune_type_llm','语言模型训练方式','basic','lora',['lora','qlora','full','frozen']),
 ('tune_type_vision_tower','视觉塔训练方式','basic','frozen',['frozen']),
 ('tune_type_connector','连接器训练方式','basic','full',['full','frozen']),
 ('conv_version','对话模板','basic','qwen2_base',['qwen2_base','pretrain']),
 ('model_max_length','最大序列长度','basic',1024,(128,8192)),
 ('per_device_train_batch_size','每卡训练 batch','basic',1,(1,8)),
 ('gradient_accumulation_steps','梯度累积步数','basic',4,(1,128)),
 ('learning_rate','学习率','lr',2e-5,(1e-7,1e-3)),
 ('num_train_epochs','训练轮数','lr',3,(1,100)),
 ('max_steps','最大优化步数（-1 按轮数）','lr',-1,(-1,100000)),
 ('warmup_ratio','预热比例','lr',0.03,(0.,0.5)),
 ('weight_decay','权重衰减','lr',0.01,(0.,1.)),
 ('lr_scheduler_type','学习率调度','lr','cosine',['cosine','linear','constant','constant_with_warmup']),
 ('optim','优化器','lr','adamw_torch',['adamw_torch']),
 ('lora_r','LoRA 秩','lora',8,(1,128)),
 ('lora_alpha','LoRA alpha','lora',16,(1,256)),
 ('lora_dropout','LoRA dropout','lora',0.05,(0.,0.5)),
 ('lora_bias','LoRA bias','lora','none',['none','all','lora_only']),
 ('evaluation_strategy','验证策略','eval_save','no',['no','steps','epoch']),
 ('eval_steps','验证间隔步数','eval_save',100,(1,100000)),
 ('per_device_eval_batch_size','每卡验证 batch','eval_save',1,(1,8)),
 ('load_best_model_at_end','结束时加载最优 checkpoint','eval_save',False,None),
 ('early_stopping_patience','早停耐心值（0 关闭）','eval_save',0,(0,100)),
 ('early_stopping_threshold','早停最小改善值','eval_save',0.,(0.,10.)),
 ('save_strategy','保存策略','eval_save','steps',['steps','epoch']),
 ('save_steps','保存间隔步数','eval_save',100,(1,100000)),
 ('save_total_limit','保留 checkpoint 数','eval_save',2,(1,10)),
 ('bf16','BF16','advanced',True,None),
 ('fp16','FP16','advanced',False,None),
 ('gradient_checkpointing','梯度检查点','advanced',True,None),
 ('seed','随机种子','advanced',42,(0,2147483647)),
]
DEFAULTS = {key: default for key, _, _, default, _ in FIELDS}

def items():
    result=[]
    for key,label,group,default,choices in FIELDS:
        field=dict(key=key,label=label,group=group,default=default,advanced=group=='advanced')
        if isinstance(choices,list):
            field.update(control='select',options=[{'label':str(x),'value':x} for x in choices])
        elif isinstance(default,bool): field['control']='switch'
        else:
            field.update(control='input-number',min=choices[0],max=choices[1],
                         step=1 if isinstance(default,int) else (1e-6 if key=='learning_rate' else 0.01))
        result.append(field)
    return result

def validate_config(raw):
    if not isinstance(raw,dict) or set(raw)-set(DEFAULTS):
        raise ValueError('Unknown Factory training parameters')
    cfg={**DEFAULTS,**raw}
    for key,_,_,default,choices in FIELDS:
        value=cfg[key]
        if isinstance(default,bool):
            valid=type(value) is bool
        elif isinstance(default,str):
            valid=isinstance(value,str) and value in choices
        else:
            valid=(type(value) is int if isinstance(default,int) else type(value) in (int,float))
            valid=valid and math.isfinite(value) and choices[0]<=value<=choices[1]
        if not valid: raise ValueError(f'Invalid Factory parameter {key}')
    if cfg['conv_version']=='pretrain' and (cfg['training_recipe']!='common' or cfg['tune_type_llm']!='frozen'):
        raise ValueError('Pretrain template is supported for common recipe with frozen language model')
    if cfg['max_steps']==0: raise ValueError('max_steps must be -1 or positive')
    if not cfg['bf16'] or cfg['fp16']:
        raise ValueError('This installed runtime currently validates BF16 precision only')
    if cfg['training_recipe']=='lora' and cfg['tune_type_llm']!='lora':
        raise ValueError('LoRA recipe requires tune_type_llm=lora')
    if cfg['training_recipe']=='qlora_int8' and cfg['tune_type_llm']!='qlora':
        raise ValueError('QLoRA int8 recipe requires tune_type_llm=qlora')
    if cfg['training_recipe']=='common' and cfg['tune_type_llm'] in ('lora','qlora'):
        raise ValueError('Common recipe requires full or frozen language model')
    if cfg['tune_type_llm']=='frozen' and cfg['tune_type_connector']=='frozen':
        raise ValueError('At least one model module must be trainable')
    if cfg['load_best_model_at_end'] or cfg['early_stopping_patience']:
        if cfg['evaluation_strategy']=='no' or not cfg['load_best_model_at_end']:
            raise ValueError('Early stopping requires evaluation and load_best_model_at_end')
        if cfg['save_strategy']!=cfg['evaluation_strategy']:
            raise ValueError('Best-model loading requires matching evaluation/save strategies')
        if cfg['save_strategy']=='steps' and cfg['save_steps'] % cfg['eval_steps']:
            raise ValueError('save_steps must be a multiple of eval_steps')
    return cfg


def upgrade_legacy(raw):
    """Read old immutable attempts without exposing old aliases to new tasks."""
    if 'model_max_length' in raw: return {**DEFAULTS,**raw}
    aliases={'max_seq_length':'model_max_length','eval_strategy':'evaluation_strategy'}
    return {**DEFAULTS,**{aliases.get(k,k):v for k,v in raw.items() if aliases.get(k,k) in DEFAULTS}}
