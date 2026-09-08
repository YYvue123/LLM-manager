"""Accept bounded inline images only; never fetch caller-supplied remote URLs."""
import base64
import binascii
from io import BytesIO
import re
from PIL import Image

MAX_IMAGE_BYTES = 5 * 1024 * 1024

def validate_image_data_url(value):
    if value is None:
        return None
    if not isinstance(value,str) or len(value)>((MAX_IMAGE_BYTES+2)//3)*4+64:
        raise ValueError('Image must be at most 5 MiB')
    match=re.fullmatch(r'data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)',value)
    if not match:
        raise ValueError('Use an inline PNG, JPEG or WebP image')
    try:
        raw=base64.b64decode(match.group(2),validate=True)
        if len(raw)>MAX_IMAGE_BYTES:
            raise ValueError('Image exceeds 5 MiB')
        with Image.open(BytesIO(raw)) as image:
            if image.format != {'png':'PNG','jpeg':'JPEG','webp':'WEBP'}[match.group(1)]:
                raise ValueError('Image format does not match its content type')
            if image.width*image.height>20_000_000 or getattr(image,'n_frames',1)!=1:
                raise ValueError('Use a single image of at most 20 million pixels')
            image.verify()
        with Image.open(BytesIO(raw)) as image:
            image.load()
    except (OSError,binascii.Error,Image.DecompressionBombError) as exc:
        raise ValueError('Invalid image data') from exc
    return value
