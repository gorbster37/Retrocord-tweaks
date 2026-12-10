import unittest

from PIL import Image, ImageDraw


def channels(color):
    return color >> 16, (color >> 8) & 0xFF, color & 0xFF


def orange_and_pink_with_white_area():
    """Like a game icon: orange background, pink character, white highlights."""
    image = Image.new("RGB", (48, 48), (240, 140, 50))
    draw = ImageDraw.Draw(image)
    draw.ellipse([8, 8, 40, 40], fill=(245, 130, 170))
    draw.rectangle([0, 30, 47, 47], fill=(255, 255, 255))
    return image


def pink_on_cream_and_gray():
    """Mostly cream and light gray, with a smaller pink subject (Kirby-style icon)."""
    image = Image.new("RGB", (48, 48), (250, 240, 215))
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 0, 47, 15], fill=(200, 200, 200))
    draw.ellipse([16, 18, 34, 36], fill=(240, 120, 160))
    return image


def gray_and_white():
    image = Image.new("RGB", (32, 32), (255, 255, 255))
    ImageDraw.Draw(image).rectangle([0, 0, 31, 15], fill=(150, 150, 150))
    return image


class VibrantColorTests(unittest.TestCase):
    def test_orange_and_pink_icon_with_white_area_is_not_white(self):
        from utils.image import vibrant_color

        red, green, blue = channels(vibrant_color(orange_and_pink_with_white_area()))
        self.assertGreater(red, 200)
        self.assertGreater(red - min(green, blue), 80, "expected orange/pink, not white or cream")
        self.assertLess(min(green, blue), 190)

    def test_small_pink_subject_beats_cream_and_gray_background(self):
        from utils.image import vibrant_color

        red, green, blue = channels(vibrant_color(pink_on_cream_and_gray()))
        self.assertGreater(red - green, 80, "expected pink, not cream or gray")
        self.assertGreater(blue, green)

    def test_gray_and_white_image_falls_back_to_the_brightest_color(self):
        from utils.image import vibrant_color

        red, green, blue = channels(vibrant_color(gray_and_white()))
        self.assertTrue(red == green == blue)
        self.assertGreater(red, 240)

    def test_a_few_colored_pixels_do_not_count_as_colorful(self):
        from utils.image import vibrant_color

        image = gray_and_white()
        image.putpixel((20, 20), (255, 0, 0))
        red, green, blue = channels(vibrant_color(image))
        self.assertTrue(red == green == blue, "a 1-pixel speck should not set the color")

    def test_mostly_black_image_still_raises(self):
        from utils.image import vibrant_color

        image = Image.new("RGB", (16, 16), (3, 3, 3))
        image.putpixel((0, 0), (200, 50, 50))
        with self.assertRaises(ValueError):
            vibrant_color(image)


if __name__ == "__main__":
    unittest.main()
