"""Compose narration below an image, without painting over its pixels."""

from PIL import Image, ImageDraw, ImageOps

from .bubble import load_font, wrap_text


def below_image(image, text, size=None):
    source = image.convert("RGB")
    if not text or not str(text).strip():
        return source if size is None else ImageOps.contain(source, size)
    width = size[0] if size else source.width
    margin = max(12, width // 32)
    font_size = max(12, width // 34)
    while True:
        font = load_font(font_size)
        lines = wrap_text(str(text).strip(), font, max(20, width - margin * 2))
        line_height = font_size + max(4, font_size // 4)
        caption_height = margin * 2 + len(lines) * line_height
        if not size or caption_height <= size[1] * 0.45 or font_size <= 10:
            break
        font_size -= 1
    if size:
        height = size[1]
        caption_height = min(caption_height, max(1, height - 30))
        picture = ImageOps.contain(
            source, (width, max(1, height - caption_height)), Image.Resampling.LANCZOS
        )
        picture_height = height - caption_height
    else:
        picture = source
        picture_height = source.height
        height = picture_height + caption_height
    canvas = Image.new("RGB", (width, height), "white")
    canvas.paste(picture, ((width - picture.width) // 2, (picture_height - picture.height) // 2))
    draw = ImageDraw.Draw(canvas)
    draw.line((margin, picture_height, width - margin, picture_height), fill="#d9deeb", width=1)
    for index, line in enumerate(lines):
        y = picture_height + margin + index * line_height
        if y + font_size > height:
            break
        draw.text((margin, y), line, font=font, fill="#263249")
    return canvas
