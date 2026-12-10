"""Picks each embed's side color from an image (a game icon, badge or avatar).

Colors are cached by image URL in IMAGE_CACHE_FILE (image_cache.json in the
data folder), so each image is downloaded and analyzed only once. These
functions download images with `requests`, which blocks, so the embed builders
that call them run in a worker thread (asyncio.to_thread), never directly on
the event loop.
"""

import colorsys
from io import BytesIO
import json
import os

from PIL import Image
import requests

from utils.custom_logger import logger
from utils.paths import IMAGE_CACHE_FILE
from utils.settings import optional_setting

EMBED_IMAGE_TIMEOUT_SECONDS = optional_setting("EMBED_IMAGE_TIMEOUT_SECONDS", 5)

# Discord's own blurple, used when an image can't be downloaded or analyzed.
DEFAULT_DISCORD_COLOR = 0x5865F2

# Pixels this close to black are ignored, so dark backgrounds don't win.
MIN_BRIGHTNESS = 50
# Badges and icons are small; anything bigger is shrunk to this first.
MAX_SAMPLE_SIZE = 64

# A pixel is "colorful" only if it is not near-white (every channel at or
# above NEAR_WHITE: white, cream), has at least MIN_SATURATION (not gray) and
# at least MIN_VALUE brightness (not a dark brown or navy). HSV values are 0-1.
NEAR_WHITE = 225
MIN_SATURATION = 0.25
MIN_VALUE = 0.35
# Below this share of colorful pixels the image counts as black/white/gray.
MIN_COLORFUL_SHARE = 0.05


def _brightness_squared(color):
    """Squared distance from black; larger is brighter. Avoids a square root."""
    return sum(channel * channel for channel in color)


def _hsv(color):
    """An (r, g, b) color as HSV, each part 0-1."""
    return colorsys.rgb_to_hsv(*(channel / 255 for channel in color))


def _is_colorful(pixel):
    """True for pixels that may set the side color (see NEAR_WHITE and friends)."""
    if min(pixel) >= NEAR_WHITE:
        return False
    _, saturation, value = _hsv(pixel)
    return saturation >= MIN_SATURATION and value >= MIN_VALUE


def _vividness(color):
    """
    Saturation weighted by brightness: HSV saturation x value squared, all 0-1.
    Saturation keeps white, cream and gray low; squaring the value favors a
    bright pink or orange over a dark red or navy of the same saturation.
    """
    _, saturation, value = _hsv(color)
    return saturation * value * value


def _main_colors(pixels, num_colors):
    """Groups pixels into up to num_colors main colors with Pillow's median cut."""
    # Quantize a 1-pixel-high strip of just these pixels.
    sample = Image.new("RGB", (len(pixels), 1))
    sample.putdata(pixels)
    quantized = sample.quantize(colors=num_colors, method=Image.Quantize.MEDIANCUT)
    palette = quantized.getpalette()
    return [tuple(palette[index * 3:index * 3 + 3]) for _, index in quantized.getcolors()]


def vibrant_color(img, num_colors=3):
    """
    Returns the most colorful of the image's main colors as an int (0xRRGGBB).

    Near-black pixels are always ignored. Of the rest, near-white, gray and
    dark pixels are set aside too, the remaining colorful pixels are grouped
    into a few main colors (Pillow median cut, no numpy or scikit-learn), and
    the group with the highest _vividness() wins. If too few colorful pixels
    are left (a black/white/gray image), the brightest main color of all
    non-dark pixels is used instead, as before.

    Raises ValueError when the image has too few non-dark pixels.
    """
    img = img.convert("RGB")
    img.thumbnail((MAX_SAMPLE_SIZE, MAX_SAMPLE_SIZE))
    pixels = [
        pixel
        for pixel in img.getdata()
        if _brightness_squared(pixel) > MIN_BRIGHTNESS * MIN_BRIGHTNESS
    ]
    if len(pixels) < num_colors:
        raise ValueError("Image does not contain enough distinct pixels")

    colorful = [pixel for pixel in pixels if _is_colorful(pixel)]
    if len(colorful) >= max(num_colors, MIN_COLORFUL_SHARE * len(pixels)):
        red, green, blue = max(_main_colors(colorful, num_colors), key=_vividness)
    else:
        red, green, blue = max(_main_colors(pixels, num_colors), key=_brightness_squared)
    return (red << 16) | (green << 8) | blue


def cache_color(image_url, cache_file=IMAGE_CACHE_FILE, num_clusters=3):
    """
    Return a cached image color, or a safe default when an image cannot load.

    Failures are not cached, so the image is tried again next time.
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
    """The embed color for an image URL. The name the embed builders use for cache_color()."""
    return cache_color(image_url, cache_file, num_clusters)


def _load_cache(cache_file):
    """Reads the color cache; a missing or unreadable file counts as empty."""
    if not os.path.exists(cache_file):
        return {}
    try:
        with open(cache_file, "r", encoding="utf-8") as cache_handle:
            data = json.load(cache_handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, json.JSONDecodeError) as error:
        logger.warning(f"Could not read image color cache: {error}")
        return {}
