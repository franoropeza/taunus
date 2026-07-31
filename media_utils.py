import base64
from io import BytesIO

from PIL import Image


def image_to_base64_data_url(
    image: Image.Image,
    *,
    max_side: int = 1_024,
    quality: int = 72,
) -> str:
    prepared_image = image.convert("RGB")
    prepared_image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)

    buffered = BytesIO()
    prepared_image.save(buffered, format="JPEG", quality=quality, optimize=True)
    encoded_image = base64.b64encode(buffered.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded_image}"
