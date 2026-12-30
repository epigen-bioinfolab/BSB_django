"""A small picture captcha made on the server (no outside service, no keys)."""
import io
import secrets

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'        # no 0/O or 1/I/L look-alikes
LENGTH = 5
WIDTH, HEIGHT = 210, 64
_rnd = secrets.SystemRandom()


def new_code():
    return ''.join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def _font(size):
    try:
        return ImageFont.load_default(size=size)    # scalable font that ships with Pillow
    except TypeError:                               # very old Pillow: tiny fixed font
        return ImageFont.load_default()


def make_png(code):
    image = Image.new('RGB', (WIDTH, HEIGHT), (243, 247, 252))
    draw = ImageDraw.Draw(image)

    for _ in range(5):                              # background scribbles
        colour = tuple(_rnd.randint(150, 215) for _ in range(3))
        draw.line([(_rnd.randint(0, WIDTH), _rnd.randint(0, HEIGHT)),
                   (_rnd.randint(0, WIDTH), _rnd.randint(0, HEIGHT))],
                  fill=colour, width=_rnd.randint(1, 3))

    font = _font(38)
    step = (WIDTH - 30) // len(code)
    for i, char in enumerate(code):                 # each letter turned and nudged
        tile = Image.new('RGBA', (52, 58), (0, 0, 0, 0))
        ImageDraw.Draw(tile).text(
            (8, 4), char, font=font,
            fill=(_rnd.randint(8, 40), _rnd.randint(60, 100), _rnd.randint(110, 160), 255))
        tile = tile.rotate(_rnd.randint(-24, 24), resample=Image.BICUBIC, expand=True)
        image.paste(tile, (10 + i * step, _rnd.randint(-2, 6)), tile)

    for _ in range(3):                              # lines drawn over the letters
        colour = tuple(_rnd.randint(120, 185) for _ in range(3))
        draw.line([(0, _rnd.randint(8, HEIGHT - 8)), (WIDTH, _rnd.randint(8, HEIGHT - 8))],
                  fill=colour, width=1)
    for _ in range(90):
        draw.point((_rnd.randint(0, WIDTH - 1), _rnd.randint(0, HEIGHT - 1)),
                   fill=tuple(_rnd.randint(60, 200) for _ in range(3)))

    image = image.filter(ImageFilter.SMOOTH)
    buffer = io.BytesIO()
    image.save(buffer, 'PNG')
    return buffer.getvalue()
