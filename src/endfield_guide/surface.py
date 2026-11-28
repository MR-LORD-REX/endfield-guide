"""Small Pillow primitives with strict text bounds for the selected Studio composition."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Literal

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

INK = "#1E3330"
MUTED = "#60726C"
ACCENT = "#197B6D"
LINE = "#D5DFD7"
RECESS = "#EFF3EC"
GOLD = "#A87B21"
Box = tuple[int, int, int, int]
Theme = Literal["light", "dark"]

PALETTES = {
    "light": {
        "background": "#F4F6F1",
        "panel": "#FFFFFF",
        "ink": INK,
        "muted": MUTED,
        "accent": ACCENT,
        "line": LINE,
        "recess": RECESS,
        "gold": GOLD,
        "identity": "#E7EEE3",
        "hero_circle": "#DCE6D5",
        "hero_line": "#D2DFCC",
        "subtle_line": "#E6ECE5",
        "inner_panel": "#F5F7F2",
        "item_tile": "#E9EEE6",
        "rating_tile": "#FAFCF7",
        "identity_line": "#CAD7C3",
    },
    "dark": {
        "background": "#101917",
        "panel": "#1A2623",
        "ink": "#E8F0EB",
        "muted": "#9BAEA6",
        "accent": "#5CC4A9",
        "line": "#34433D",
        "recess": "#26342F",
        "gold": "#E4BC68",
        "identity": "#1D2D27",
        "hero_circle": "#2B3B32",
        "hero_line": "#34483A",
        "subtle_line": "#33413A",
        "inner_panel": "#202E29",
        "item_tile": "#2A3932",
        "rating_tile": "#26352E",
        "identity_line": "#405044",
    },
}


@lru_cache(maxsize=120)
def font(root: Path, size: int, weight: str) -> ImageFont.FreeTypeFont:
    """Use the Barlow type family already bundled with the character-card references."""
    return ImageFont.truetype(str(root / "assets/fonts" / f"barlow-{weight}.ttf"), size)


class Surface:
    """Draw fixed-size content and reject any text that would be clipped or ellipsized."""

    def __init__(self, root: Path, width: int = 1920, height: int = 1440, theme: Theme = "light") -> None:
        if theme not in PALETTES:
            raise ValueError("theme must be 'light' or 'dark'")
        self.root = root
        self.theme = theme
        self.palette = PALETTES[theme]
        self.image = Image.new("RGBA", (width, height), self.background)
        self.draw = ImageDraw.Draw(self.image)
        self.text_records: list[dict] = []
        self.image_records: list[dict] = []
        self.regions: list[dict] = []
        self.active_region = ("card", (0, 0, width, height))

    @property
    def background(self) -> str:
        return self.palette["background"]

    @property
    def panel_color(self) -> str:
        return self.palette["panel"]

    @property
    def ink(self) -> str:
        return self.palette["ink"]

    @property
    def muted(self) -> str:
        return self.palette["muted"]

    @property
    def accent(self) -> str:
        return self.palette["accent"]

    @property
    def line_color(self) -> str:
        return self.palette["line"]

    @property
    def recess(self) -> str:
        return self.palette["recess"]

    @property
    def gold(self) -> str:
        return self.palette["gold"]

    def color(self, value: str) -> str:
        """Translate the original light palette to its dark-theme equivalent."""
        if self.theme == "light":
            return value
        colors = {
            "#F4F6F1": self.background,
            "#FFFFFF": self.panel_color,
            INK: self.ink,
            MUTED: self.muted,
            ACCENT: self.accent,
            LINE: self.line_color,
            RECESS: self.recess,
            GOLD: self.gold,
            "#E7EEE3": self.palette["identity"],
            "#DCE6D5": self.palette["hero_circle"],
            "#D2DFCC": self.palette["hero_line"],
            "#E6ECE5": self.palette["subtle_line"],
            "#F5F7F2": self.palette["inner_panel"],
            "#E9EEE6": self.palette["item_tile"],
            "#FAFCF7": self.palette["rating_tile"],
            "#CAD7C3": self.palette["identity_line"],
            "#D6AE60": "#C99D48",
            "#D38591": "#CB8290",
            "#23877A": "#48B29D",
            "#B6C9BB": "#789184",
        }
        return colors.get(value.upper(), value)

    def region(self, name: str, box: Box) -> None:
        """Set the semantic drawing region used by the post-render layout audit."""
        self.active_region = (name, box)
        self.regions.append({"name": name, "box": box})

    def panel(self, box: Box, fill: str | None = None, outline: str | None = None, radius: int = 12) -> None:
        """Draw one softly rounded white panel."""
        self.draw.rounded_rectangle(
            box,
            radius=radius,
            fill=self.color(fill) if fill else self.panel_color,
            outline=self.color(outline) if outline else self.line_color,
        )

    def line(self, start_x: int, position_y: int, right: int, fill: str | None = None) -> None:
        """Separate related rows with a low-contrast rule."""
        self.draw.line(
            (start_x, position_y, right, position_y),
            fill=self.color(fill) if fill else self.line_color,
            width=1,
        )

    def text(
        self,
        box: Box,
        value: object,
        size: int = 22,
        *,
        weight: str = "semibold",
        fill: str | None = None,
        align: str = "left",
        minimum: int | None = None,
        max_lines: int | None = None,
    ) -> int:
        """Wrap a complete label inside its box; fail instead of hiding information."""
        start_x, start_y, right, bottom = box
        fill = self.color(fill) if fill else self.ink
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
            {
                "value": text,
                "size": size,
                "weight": weight,
                "box": box,
                "ink": ink_boxes,
                "section": self.active_region[0],
            }
        )
        return height

    def paste(self, source: Image.Image | None, box: Box, *, tint: str | None = None) -> None:
        """Contain an icon in its box without stretching or cropping it."""
        self.image_records.append(
            {
                "section": self.active_region[0],
                "region": self.active_region[1],
                "box": box,
                "available": source is not None,
            }
        )
        if source is None:
            self.placeholder(box, "?")
            return
        width, height = box[2] - box[0], box[3] - box[1]
        image = source.convert("RGBA")
        if tint:
            mask = image.getchannel("A")
            if mask.getextrema() == (255, 255):
                channels = image.split()
                mask = ImageChops.darker(ImageChops.darker(channels[0], channels[1]), channels[2])
                mask = mask.point(lambda value: max(0, min(255, round((value - 160) * 255 / 95))))
            image = Image.new("RGBA", image.size, self.color(tint))
            image.putalpha(mask)
        image = ImageOps.contain(image, (width, height), Image.Resampling.LANCZOS)
        self.image.alpha_composite(
            image, (box[0] + (width - image.width) // 2, box[1] + (height - image.height) // 2)
        )

    def portrait(self, source: Image.Image | None, box: Box) -> None:
        """Clip a source portrait to a rounded square."""
        self.image_records.append(
            {
                "section": self.active_region[0],
                "region": self.active_region[1],
                "box": box,
                "available": source is not None,
            }
        )
        if source is None:
            self.placeholder(box, "?")
            return
        width, height = box[2] - box[0], box[3] - box[1]
        image = ImageOps.fit(source, (width, height), Image.Resampling.LANCZOS).convert("RGBA")
        mask = Image.new("L", image.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, height - 1), radius=9, fill=255)
        tile = Image.new("RGBA", image.size, self.recess)
        tile.alpha_composite(image)
        tile.putalpha(mask)
        self.image.alpha_composite(tile, box[:2])

    def heading(self, box: Box, title: str, detail: str, count: int | None = None) -> None:
        """Use a bold title and a brief source-oriented subtitle."""
        start_x, start_y, right, _ = box
        self.draw.rectangle((start_x + 18, start_y + 20, start_x + 22, start_y + 47), fill=self.accent)
        self.text((start_x + 34, start_y + 16, right - 60, start_y + 52), title, 30, weight="bold")
        self.text((start_x + 20, start_y + 56, right - 20, start_y + 81), detail, 18, fill=self.muted)
        if count is not None:
            self.panel((right - 51, start_y + 17, right - 17, start_y + 48), fill=self.recess, radius=5)
            self.text(
                (right - 50, start_y + 22, right - 18, start_y + 46),
                f"{count:02}",
                20,
                fill=self.accent,
                align="center",
            )

    def icon_tile(self, source: Image.Image | None, box: Box) -> None:
        """Put the original light game glyph on the dark tile used in the reference cards."""
        self.panel(box, fill=self.ink, outline=self.ink, radius=9)
        inner = (box[0] + 6, box[1] + 6, box[2] - 6, box[3] - 6)
        if source is None:
            self.placeholder(inner, "?")
        else:
            self.paste(source, inner)

    def placeholder(self, box: Box, label: str) -> None:
        """Draw a stable fallback tile when an optional source icon is unavailable."""
        self.panel(box, fill=self.recess, outline=self.line_color, radius=7)
        short = "".join(word[0] for word in label.split() if word)[:2].upper() or "?"
        self.text(box, short, max(12, min(22, (box[2] - box[0]) // 2)), fill=self.muted, align="center")
