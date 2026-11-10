"""Bounded single-image ZIP format. No archive paths become server paths unchecked."""
import json
import stat
import zipfile
from pathlib import Path, PurePosixPath

MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_UNPACKED_BYTES = 2 * 1024 * 1024 * 1024

def safe_name(name):
    p = PurePosixPath(name)
    if not name or chr(92) in name or ':' in name or p.is_absolute() or '..' in p.parts:
        raise ValueError('Unsafe archive/image path')
    return p

def locate_image(image, files):
    """Map a sample image reference onto one file stored under images/.

    Accepts the platform path images/<file>, a LLaVA-style relative path such as
    coco/train2017/<id>.jpg when that file lives at images/coco/train2017/<id>.jpg,
    or a unique basename match anywhere under images/.
    """
    rel = str(safe_name(image))
    if rel in files:
        if not rel.startswith('images/'):
            raise ValueError('Images must be inside images/ and at most 20 MiB each')
        return rel
    nested = str(safe_name('images/' + rel))
    if nested in files:
        return nested
    base = PurePosixPath(rel).name
    matches = sorted(name for name in files if name.startswith('images/') and PurePosixPath(name).name == base)
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f'Multiple images named {base}; set image to one path under images/')
    return None

def normalize_unpacked_dataset(directory):
    """Rewrite train.json image fields onto files that exist under images/."""
    directory = Path(directory)
    data_path = directory / 'train.json'
    samples = json.loads(data_path.read_text(encoding='utf-8'))
    names = {item.relative_to(directory).as_posix() for item in directory.rglob('*') if item.is_file()}
    changed = False
    for sample in samples:
        image = sample.get('image')
        if image is None:
            continue
        sid = sample.get('id', '')
        if not isinstance(image, str):
            raise ValueError(f'Missing image for {sid}')
        resolved = locate_image(image, names)
        if resolved is None:
            raise ValueError(f'Missing image for {sid}')
        target = directory.joinpath(*PurePosixPath(resolved).parts)
        if target.stat().st_size > 20 * 1024 * 1024:
            raise ValueError('Images must be inside images/ and at most 20 MiB each')
        if image != resolved:
            sample['image'] = resolved
            changed = True
    if changed:
        data_path.write_text(json.dumps(samples, ensure_ascii=False), encoding='utf-8')
    return samples

def inspect_zip(path, destination=None):
    if path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError('ZIP exceeds 512 MiB')
    with zipfile.ZipFile(path) as z:
        entries = z.infolist()
        if len(entries) > 20000 or sum(i.file_size for i in entries) > MAX_UNPACKED_BYTES:
            raise ValueError('ZIP exceeds file count or expanded size limit')
        names = set()
        files = {}
        for i in entries:
            name = str(safe_name(i.filename))
            if name in names or stat.S_ISLNK(i.external_attr >> 16):
                raise ValueError('Duplicate path or symbolic link in ZIP')
            names.add(name)
            if not i.is_dir():
                files[name] = i
        if 'train.json' not in files or files['train.json'].file_size > 20 * 1024 * 1024:
            raise ValueError('ZIP must contain train.json at its root (maximum 20 MiB)')
        samples = json.loads(z.read('train.json'))
        if not isinstance(samples, list) or not 1 <= len(samples) <= 10000:
            raise ValueError('train.json must be an array of 1..10000 samples')
        ids = set()
        for sample in samples:
            if not isinstance(sample, dict):
                raise ValueError('Each sample must be an object')
            sid = sample.get('id')
            if not isinstance(sid, str) or not sid or sid in ids:
                raise ValueError('Sample IDs must be nonempty unique strings')
            ids.add(sid)
            image = sample.get('image')
            if image is not None:
                if not isinstance(image, str):
                    raise ValueError(f'Missing image for {sid}')
                resolved = locate_image(image, files)
                if resolved is None:
                    raise ValueError(f'Missing image for {sid}')
                if files[resolved].file_size > 20 * 1024 * 1024:
                    raise ValueError('Images must be inside images/ and at most 20 MiB each')
                sample['image'] = resolved
            turns = sample.get('conversations')
            if not isinstance(turns, list) or len(turns) < 2 or len(turns) % 2:
                raise ValueError('Conversations must contain human/gpt pairs')
            for n, turn in enumerate(turns):
                if not isinstance(turn, dict) or turn.get('from') != ('human' if n % 2 == 0 else 'gpt'):
                    raise ValueError('Conversation roles must alternate human/gpt')
                if not isinstance(turn.get('value'), str) or not turn['value'].strip():
                    raise ValueError('Conversation text must be nonempty')
            if turns[0]['value'].count('<image>') != (1 if image is not None else 0) or any('<image>' in t['value'] for t in turns[1:]):
                raise ValueError('Image samples require one first-turn <image>; text samples must not contain <image>')
        if destination is not None:
            destination.mkdir(parents=True, exist_ok=False)
            for entry in entries:
                target = destination.joinpath(*safe_name(entry.filename).parts)
                if entry.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(entry) as src, target.open('xb') as dst:
                        import shutil
                        shutil.copyfileobj(src, dst, 1024 * 1024)
            (destination / 'train.json').write_text(json.dumps(samples, ensure_ascii=False), encoding='utf-8')
        return samples


def inspect_dataset(path, destination=None):
    """Normalize supervised JSON/JSONL/CSV/TXT; plain unlabeled prose is rejected."""
    import csv
    import io
    if path.suffix.lower() == '.zip':
        return inspect_zip(path, destination)
    if path.stat().st_size > 20 * 1024 * 1024:
        raise ValueError('Text training data exceeds 20 MiB')
    text = path.read_text(encoding='utf-8-sig')
    try:
        if path.suffix.lower() == '.json':
            rows = json.loads(text)
        elif path.suffix.lower() in ('.jsonl', '.txt'):
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        elif path.suffix.lower() == '.csv':
            rows = list(csv.DictReader(io.StringIO(text)))
        else:
            raise ValueError('Use ZIP, JSON, JSONL, CSV or TXT containing JSONL records')
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise ValueError('Supervised text requires conversations, prompt/response or instruction/output records; TXT must contain JSONL') from exc
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10000:
        raise ValueError('Training data must contain 1..10000 records')
    samples = []
    ids = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or row.get('image') is not None:
            raise ValueError('Text records must be objects without images; upload images in ZIP')
        sid = str(row.get('id', index + 1))
        if not sid or sid in ids:
            raise ValueError('Sample IDs must be nonempty and unique')
        ids.add(sid)
        turns = row.get('conversations')
        if turns is None:
            prompt = row.get('prompt', row.get('instruction'))
            answer = row.get('response', row.get('output', row.get('answer')))
            context = row.get('input', '')
            if not isinstance(context, str):
                raise ValueError('Instruction input must be text')
            if context and isinstance(prompt, str):
                prompt += '\n' + context
            turns = [{'from': 'human', 'value': prompt}, {'from': 'gpt', 'value': answer}]
        if not isinstance(turns, list) or len(turns) < 2 or len(turns) % 2:
            raise ValueError('Conversations require human/gpt pairs')
        for n, turn in enumerate(turns):
            if (not isinstance(turn, dict) or turn.get('from') != ('human' if n % 2 == 0 else 'gpt')
                or not isinstance(turn.get('value'), str) or not turn['value'].strip()
                or '<image>' in turn['value']):
                raise ValueError('Invalid supervised text conversation or image placeholder')
        samples.append({'id': sid, 'conversations': turns})
    if destination is not None:
        destination.mkdir(parents=True, exist_ok=False)
        (destination / 'train.json').write_text(json.dumps(samples, ensure_ascii=False), encoding='utf-8')
    return samples
