"""Bounded single-image ZIP format. No archive paths become server paths unchecked."""
import json
import stat
import zipfile
from pathlib import PurePosixPath

MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_UNPACKED_BYTES = 2 * 1024 * 1024 * 1024

def safe_name(name):
    p = PurePosixPath(name)
    if not name or chr(92) in name or ':' in name or p.is_absolute() or '..' in p.parts:
        raise ValueError('Unsafe archive/image path')
    return p

def inspect_zip(path, destination=None):
    if path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError('ZIP exceeds 512 MiB')
    with zipfile.ZipFile(path) as z:
        entries = z.infolist()
        if len(entries) > 20000 or sum(i.file_size for i in entries) > MAX_UNPACKED_BYTES:
            raise ValueError('ZIP exceeds file count or expanded size limit')
        names = set()
        for i in entries:
            name = str(safe_name(i.filename))
            if name in names or stat.S_ISLNK(i.external_attr >> 16):
                raise ValueError('Duplicate path or symbolic link in ZIP')
            names.add(name)
        if 'train.json' not in names or z.getinfo('train.json').file_size > 20 * 1024 * 1024:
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
            if not isinstance(image, str) or str(safe_name(image)) not in names:
                raise ValueError(f'Missing image for {sid}')
            if not image.startswith('images/') or z.getinfo(image).file_size > 20 * 1024 * 1024:
                raise ValueError('Images must be inside images/ and at most 20 MiB each')
            turns = sample.get('conversations')
            if not isinstance(turns, list) or len(turns) < 2 or len(turns) % 2:
                raise ValueError('Conversations must contain human/gpt pairs')
            for n, turn in enumerate(turns):
                if not isinstance(turn, dict) or turn.get('from') != ('human' if n % 2 == 0 else 'gpt'):
                    raise ValueError('Conversation roles must alternate human/gpt')
                if not isinstance(turn.get('value'), str) or not turn['value'].strip():
                    raise ValueError('Conversation text must be nonempty')
            if turns[0]['value'].count('<image>') != 1 or any('<image>' in t['value'] for t in turns[1:]):
                raise ValueError('Exactly one <image> is required in the first human turn')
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
        return samples
