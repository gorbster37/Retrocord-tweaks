from io import BytesIO
import json
import os

from PIL import Image
import requests

from utils.custom_logger import logger
from utils.paths import IMAGE_CACHE_FILE

try:
    from config.config import EMBED_IMAGE_TIMEOUT_SECONDS
except ImportError:
    EMBED_IMAGE_TIMEOUT_SECONDS = 5


DEFAULT_DISCORD_COLOR = 0x5865F2

# Pixels this close to black are ignored, so dark backgrounds don't win.
MIN_BRIGHTNESS = 50
# Badges and icons are small; anything bigger is shrunk to this first.
MAX_SAMPLE_SIZE = 64


def vibrant_color(img, num_colors=3):
    """
    Returns the brightest of the image's main colors as an int (0xRRGGBB).

    Groups the non-dark pixels into a few main colors with Pillow's
    median-cut quantizer, then picks the brightest group, like the previous
    KMeans approach did, without needing scikit-learn or numpy.
    """
    img = img.convert("RGB")
    img.thumbnail((MAX_SAMPLE_SIZE, MAX_SAMPLE_SIZE))
    pixels = [
        pixel
        for pixel in img.getdata()
        if sum(channel * channel for channel in pixel) > MIN_BRIGHTNESS * MIN_BRIGHTNESS
    ]
    if len(pixels) < num_colors:
        raise ValueError("Image does not contain enough distinct pixels")

    sample = Image.new("RGB", (len(pixels), 1))
    sample.putdata(pixels)
    quantized = sample.quantize(colors=num_colors, method=Image.Quantize.MEDIANCUT)
    palette = quantized.getpalette()
    colors = [tuple(palette[index * 3:index * 3 + 3]) for _, index in quantized.getcolors()]
    red, green, blue = max(colors, key=lambda color: sum(channel * channel for channel in color))
    return (red << 16) | (green << 8) | blue


def cache_color(image_url, cache_file=IMAGE_CACHE_FILE, num_clusters=3):
    """
    Return a cached image color, or a safe default when an image cannot load.

    This downloads the image, so call it off the event loop
    (asyncio.to_thread), never directly from async code.
    """
    cached_data = _load_cache(cache_file)
    if image_url in cached_data:
        return cached_data[image_url]

    try:
        response = requests.get(image_url, timeout=EMBED_IMAGE_TIMEOUT_SECONDS)
        response.raise_for_status()
        color = vibrant_color(Image.open(BytesIO(response.content)), num_clusters)
    except (OSError, ValueError, requests.RequestException) as error:
        logger.warning(f"Could not determine Discord color for image: {error}")
        return DEFAULT_DISCORD_COLOR

    cached_data[image_url] = color
    try:
        with open(cache_file, "w", encoding="utf-8") as cache_handle:
            json.dump(cached_data, cache_handle)
    except OSError as error:
        logger.warning(f"Could not save image color cache: {error}")
    return color


def get_discord_color(image_url, cache_file=IMAGE_CACHE_FILE, num_clusters=3):
    return cache_color(image_url, cache_file, num_clusters)


def _load_cache(cache_file):
    if not os.path.exists(cache_file):
        return {}
    try:
        with open(cache_file, "r", encoding="utf-8") as cache_handle:
            data = json.load(cache_handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, json.JSONDecodeError) as error:
        logger.warning(f"Could not read image color cache: {error}")
        return {}
