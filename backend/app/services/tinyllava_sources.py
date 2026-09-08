"""Architecture-based native checkpoint resolution; aliases are deployment data."""
import json
from pathlib import Path
from app.config import settings

def resolve_source(path):
    root=Path(settings.HXPROJECT_ROOT).resolve()
    profile_path=Path(settings.TINYLLAVA_MODEL_PROFILES)
    profiles=json.loads(profile_path.read_text())
    candidate=Path(path)
    if not candidate.is_absolute(): candidate=root/'Tinyllava_vllm'/candidate
    candidate=candidate.resolve()
    aliases=profiles.get('aliases',{})
    for old,new in aliases.items():
        old_path=Path(old)
        if not old_path.is_absolute(): old_path=root/'Tinyllava_vllm'/old_path
        if candidate==old_path.resolve():
            candidate=(root/new).resolve(); break
    if not candidate.is_relative_to(root): raise ValueError('Training source must be inside HXPROJECT_ROOT')
    config=json.loads((candidate/'config.json').read_text())
    if config.get('model_type')!='tinyllava': raise ValueError('Select a native TinyLLaVA checkpoint')
    architecture=config.get('text_config',{}).get('model_type','')+':'+config.get('vision_config',{}).get('model_type','')
    profile=profiles.get('architectures',{}).get(architecture)
    if not profile or architecture!='qwen2:siglip_vision_model':
        raise ValueError('No validated training/export adapter for this model architecture')
    if not any(candidate.glob('*.safetensors')) and not any(candidate.glob('pytorch_model*.bin')):
        raise ValueError('Native checkpoint weights are missing')
    processor=candidate/'preprocessor_config.json'
    if not processor.is_file(): processor=(root/profile['processor']).resolve()
    if not processor.is_relative_to(root): raise ValueError('Processor must be inside HXPROJECT_ROOT')
    image_config=json.loads(processor.read_text()); image_config=image_config.get('image_processor',image_config)
    expected=config['vision_config'].get('image_size')
    size=image_config.get('size',{})
    if isinstance(size,dict) and expected not in (size.get('height'),size.get('shortest_edge')):
        raise ValueError('Image processor resolution does not match the vision tower; install its processor')
    return dict(source=str(candidate),processor=str(processor),architecture=architecture,
                conv_version=profile['conv_version'])

def supported_source(path):
    try: resolve_source(path); return True
    except (ValueError,OSError,KeyError,TypeError): return False
