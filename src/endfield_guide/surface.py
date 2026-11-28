"""Small Pillow primitives with strict text bounds for the selected Studio composition."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

INK = "#1E3330"
MUTED = "#60726C"
ACCENT = "#197B6D"
LINE = "#D5DFD7"
RECESS = "#EFF3EC"
GOLD = "#A87B21"
Box = tuple[int, int, int, int]


@lru_cache(maxsize=120)
def font(root: Path, size: int, weight: str) -> ImageFont.FreeTypeFont:
    """Use the Barlow type family already bundled with the character-card references."""
    return ImageFont.truetype(str(root / "assets/fonts" / f"barlow-{weight}.ttf"), size)


class Surface:
    """Draw fixed-size content and reject any text that would be clipped or ellipsized."""

    def __init__(self, root: Path, width: int = 1920, height: int = 1440) -> None:
        self.root = root
        self.image = Image.new("RGBA", (width, height), "#F4F6F1")
        self.draw = ImageDraw.Draw(self.image)
        self.text_records: list[dict] = []

    def panel(self, box: Box, fill: str = "#FFFFFF", outline: str = LINE, radius: int = 12) -> None:
        """Draw one softly rounded white panel."""
        self.draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline)

    def line(self, start_x: int, position_y: int, right: int, fill: str = LINE) -> None:
        """Separate related rows with a low-contrast rule."""
        self.draw.line((start_x, position_y, right, position_y), fill=fill, width=1)

    def text(
        self,
        box: Box,
        value: object,
        size: int = 22,
        *,
        weight: str = "semibold",
        fill: str = INK,
        align: str = "left",
        minimum: int | None = None,
        max_lines: int | None = None,
    ) -> int:
        """Wrap a complete label inside its box; fail instead of hiding information."""
        start_x, start_y, right, bottom = box
        text = str(value)
        lower = size if minimum is None else minimum
        while size >= lower:
            face = font(self.root, size, weight)
            wrapped = []
            too_wide = False
            for paragraph in text.splitlines() or [""]:
                current = ""
                for word in paragraph.split():
                    if face.getlength(word) > right - start_x:
                        too_wide = True
                    candidate = f"{current} {word}".strip()
                    if current and face.getlength(candidate) > right - start_x:
                        wrapped.append(current)
                        current = word
                    else:
                        current = candidate
                wrapped.append(current)
            leading = math.ceil(size * 1.18)
            height = (len(wrapped) - 1) * leading + size
            if (
                not too_wide
                and height <= bottom - start_y
                and (max_lines is None or len(wrapped) <= max_lines)
            ):
                break
            size -= 1
        else:
            raise ValueError(f"Text does not fit {box}: {text!r} (minimum {lower}px)")
        if start_x < 0 or start_y < 0 or right > self.image.width or bottom > self.image.height:
            raise ValueError(f"Text container is outside the card: {text!r}")
        ink_boxes = []
        for index, row in enumerate(wrapped):
            position_x = float(start_x)
            if align == "center":
                position_x += (right - start_x - face.getlength(row)) / 2
            elif align == "right":
                position_x = right - face.getlength(row)
            position_y = start_y + index * leading
            bounds = self.draw.textbbox((position_x, position_y), row, font=face, anchor="lt")
            if bounds[0] < start_x - 1 or bounds[2] > right + 1 or bounds[3] > bottom + 1:
                raise ValueError(f"Text ink is outside its container: {text!r}")
            self.draw.text((position_x, position_y), row, font=face, fill=fill, anchor="lt")
            ink_boxes.append(bounds)
        self.text_records.append(
            {"value": text, "size": size, "weight": weight, "box": box, "ink": ink_boxes}
        )
        return height

    def paste(self, source: Image.Image | None, box: Box, *, tint: str | None = None) -> None:
        """Contain an icon in its box without stretching or cropping it."""
        if source is None:
            raise ValueError(f"Missing image for {box}")
        width, height = box[2] - box[0], box[3] - box[1]
        image = source.convert("RGBA")
        if tint:
            mask = image.getchannel("A")
            if mask.getextrema() == (255, 255):
                channels = image.split()
                mask = ImageChops.darker(ImageChops.darker(channels[0], channels[1]), channels[2])
                mask = mask.point(lambda value: max(0, min(255, round((value - 160) * 255 / 95))))
            image = Image.new("RGBA", image.size, tint)
            image.putalpha(mask)
        image = ImageOps.contain(image, (width, height), Image.Resampling.LANCZOS)
        self.image.alpha_composite(
            image, (box[0] + (width - image.width) // 2, box[1] + (height - image.height) // 2)
        )

    def portrait(self, source: Image.Image | None, box: Box) -> None:
        """Clip a source portrait to a rounded square."""
        if source is None:
            raise ValueError("Missing character portrait")
        width, height = box[2] - box[0], box[3] - box[1]
        image = ImageOps.fit(source, (width, height), Image.Resampling.LANCZOS).convert("RGBA")
        mask = Image.new("L", image.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, height - 1), radius=9, fill=255)
        tile = Image.new("RGBA", image.size, RECESS)
        tile.alpha_composite(image)
        tile.putalpha(mask)
        self.image.alpha_composite(tile, box[:2])

    def heading(self, box: Box, title: str, detail: str, count: int | None = None) -> None:
        """Use a bold title and a brief source-oriented subtitle."""
        start_x, start_y, right, _ = box
        self.draw.rectangle((start_x + 18, start_y + 20, start_x + 22, start_y + 47), fill=ACCENT)
        self.text((start_x + 34, start_y + 16, right - 60, start_y + 52), title, 30, weight="bold")
        self.text((start_x + 20, start_y + 56, right - 20, start_y + 81), detail, 18, fill=MUTED)
        if count is not None:
            self.panel((right - 51, start_y + 17, right - 17, start_y + 48), fill=RECESS, radius=5)
            self.text(
                (right - 50, start_y + 22, right - 18, start_y + 46),
                f"{count:02}",
                20,
                fill=ACCENT,
                align="center",
            )

    def icon_tile(self, source: Image.Image | None, box: Box) -> None:
        """Put the original light game glyph on the dark tile used in the reference cards."""
        self.panel(box, fill=INK, outline=INK, radius=9)
        self.paste(source, (box[0] + 6, box[1] + 6, box[2] - 6, box[3] - 6))
