"""Built-in file icons: smooth vector shapes rendered to PNG at the display scale.

No shell calls, file reads or extra dependencies: a tiny signed-distance
rasterizer draws anti-aliased shapes and a minimal PNG encoder hands them to Tk.
"""
from math import hypot
from pathlib import PureWindowsPath
import base64
import struct
import tkinter as tk
import zlib


EXTENSIONS = {
    "pdf": "pdf",
    "word": "doc docx docm odt rtf pages",
    "sheet": "xls xlsx xlsm xlsb ods csv tsv numbers",
    "slides": "ppt pptx pptm odp key",
    "text": "txt md markdown log rst ini cfg conf",
    "image": "jpg jpeg png gif bmp webp tiff tif svg ico heic heif raw",
    "audio": "mp3 wav flac aac ogg opus m4a wma aiff",
    "video": "mp4 mkv avi mov wmv webm m4v mpg mpeg ts",
    "archive": "zip rar 7z tar gz bz2 xz tgz zst cab iso",
    "code": "py pyw js ts jsx tsx html htm css scss json xml yaml yml c cpp h hpp cs java rs go sh ps1 bat cmd sql",
    "app": "exe msi msix dll com app apk",
}
SUFFIX_TYPES = {suffix: category for category, suffixes in EXTENSIONS.items()
                for suffix in suffixes.split()}
COLORS = {"folder": "#F4B63F", "file": "#7D8B97", "pdf": "#D93A3F",
          "word": "#2F6FDB", "sheet": "#1F9D62", "slides": "#E0612F",
          "text": "#5F7488", "image": "#1497D4", "audio": "#8B5CF6",
          "video": "#C8399E", "archive": "#B7802A", "code": "#13948C", "app": "#5B6BDA"}

# Layout in design pixels (100 % scale): checkbox, gap, type icon.
WIDTH, HEIGHT = 60, 22
CHECK_LEFT, CHECK_SIZE = 12, 16
ICON_LEFT = 36
TYPE_COLUMN = 32  # pixels from here on (at 100 %) belong to the type icon only


def file_type(name, kind="file"):
    if kind == "directory":
        return "folder"
    if kind != "file":
        return "file"  # An unreadable object's type must not be guessed.
    return SUFFIX_TYPES.get(PureWindowsPath(name).suffix.lstrip(".").casefold(), "file")


# Signed distance functions in design units (negative = inside the shape).

def _box(px, py, x0, y0, x1, y1, radius=0.0):
    cx, cy, hx, hy = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    qx, qy = abs(px - cx) - hx + radius, abs(py - cy) - hy + radius
    return hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - radius


def _circle(px, py, cx, cy, radius):
    return hypot(px - cx, py - cy) - radius


def _segment(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy or 1.0)))
    return hypot(px - ax - t * dx, py - ay - t * dy)


def _stroke(px, py, points, width):
    return min(_segment(px, py, *points[i], *points[i + 1]) for i in range(len(points) - 1)) - width / 2


def _polygon(px, py, points, radius=0.0):
    distance = min(_segment(px, py, *points[i - 1], *points[i]) for i in range(len(points)))
    inside = False
    for i in range(len(points)):
        (ax, ay), (bx, by) = points[i - 1], points[i]
        if (ay > py) != (by > py) and px < (bx - ax) * (py - ay) / (by - ay) + ax:
            inside = not inside
    return (-distance if inside else distance) - radius


# Colours.

def _rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def _mix(color, other, amount):
    return tuple(round(a + (b - a) * amount) for a, b in zip(color, other))


WHITE = (255, 255, 255)


def _gradient(top, bottom, y0, y1):
    return lambda x, y: _mix(top, bottom, max(0.0, min(1.0, (y - y0) / (y1 - y0))))


# Shapes. Page icons use a 20 x 20 design box.

def _letters_pdf(x, y):
    width = 1.15
    p = _stroke(x, y, [(5.6, 15.6), (5.6, 10.4), (6.9, 10.4), (7.6, 11.1), (7.6, 12.2), (6.9, 12.9), (5.6, 12.9)], width)
    d = _stroke(x, y, [(9.1, 10.4), (9.1, 15.6), (10.0, 15.6), (11.0, 14.6), (11.0, 11.4), (10.0, 10.4), (9.1, 10.4)], width)
    f = min(_stroke(x, y, [(14.6, 10.4), (12.6, 10.4), (12.6, 15.6)], width),
            _stroke(x, y, [(12.6, 12.9), (14.1, 12.9)], width))
    return min(p, d, f)


GLYPHS = {
    "text": lambda x, y: min(_stroke(x, y, [(6.6, 9.6), (13.4, 9.6)], 1.3),
                             _stroke(x, y, [(6.6, 12.4), (13.4, 12.4)], 1.3),
                             _stroke(x, y, [(6.6, 15.2), (11.0, 15.2)], 1.3)),
    "pdf": _letters_pdf,
    "word": lambda x, y: _stroke(x, y, [(5.9, 9.6), (7.7, 15.6), (10.0, 11.2), (12.3, 15.6), (14.1, 9.6)], 1.5),
    "sheet": lambda x, y: min(abs(_box(x, y, 6.0, 9.2, 14.0, 16.0, 1.0)) - 0.6,
                              _stroke(x, y, [(10.0, 9.2), (10.0, 16.0)], 1.1),
                              _stroke(x, y, [(6.0, 12.6), (14.0, 12.6)], 1.1)),
    "slides": lambda x, y: min(_box(x, y, 6.0, 12.8, 7.9, 16.0, 0.6), _box(x, y, 9.05, 10.2, 10.95, 16.0, 0.6),
                               _box(x, y, 12.1, 8.6, 14.0, 16.0, 0.6)),
    "image": lambda x, y: min(_polygon(x, y, [(5.6, 16.2), (8.8, 11.2), (11.2, 14.4), (12.6, 12.6), (14.6, 16.2)], 0.35),
                              _circle(x, y, 12.6, 9.4, 1.35)),
    "audio": lambda x, y: min(_circle(x, y, 7.6, 15.0, 1.75), _circle(x, y, 12.4, 13.6, 1.75),
                              _stroke(x, y, [(9.1, 15.0), (9.1, 8.9), (13.9, 7.9), (13.9, 13.6)], 1.25)),
    "video": lambda x, y: _polygon(x, y, [(8.3, 9.6), (8.3, 15.8), (13.4, 12.7)], 0.55),
    "archive": lambda x, y: min(_box(x, y, 8.7, 2.2, 10.0, 3.6, 0.3), _box(x, y, 10.0, 3.6, 11.3, 5.0, 0.3),
                                _box(x, y, 8.7, 5.0, 10.0, 6.4, 0.3), _box(x, y, 10.0, 6.4, 11.3, 7.8, 0.3),
                                abs(_box(x, y, 8.3, 9.6, 11.7, 15.6, 1.0)) - 0.65),
    "code": lambda x, y: min(_stroke(x, y, [(8.0, 10.2), (5.9, 12.7), (8.0, 15.2)], 1.35),
                             _stroke(x, y, [(12.0, 10.2), (14.1, 12.7), (12.0, 15.2)], 1.35),
                             _stroke(x, y, [(10.9, 9.8), (9.1, 15.6)], 1.2)),
    "app": lambda x, y: min(_box(x, y, 6.2, 9.4, 9.4, 12.6, 0.9), _box(x, y, 10.6, 9.4, 13.8, 12.6, 0.9),
                            _box(x, y, 6.2, 13.8, 9.4, 17.0, 0.9), _box(x, y, 10.6, 13.8, 13.8, 17.0, 0.9)),
}


def _page_layers(category, dark):
    """Coloured page with a folded corner and a white type symbol."""
    base = _rgb(COLORS[category])
    if dark:
        base = _mix(base, WHITE, 0.12)
    inset = [(4.7, 2.7), (11.5, 2.7), (15.3, 6.5), (15.3, 17.3), (4.7, 17.3)]
    layers = [
        # Soft shadow below the page gives depth on light backgrounds.
        (lambda x, y: _polygon(x, y - 0.6, inset, 1.4), (0, 0, 0), 0.0 if dark else 0.10),
        (lambda x, y: _polygon(x, y, inset, 1.2), _gradient(_mix(base, WHITE, 0.18), base, 2, 18), 1.0),
        (lambda x, y: _polygon(x, y, [(11.6, 1.6), (11.6, 6.4), (16.4, 6.4)], 0.35), _mix(base, WHITE, 0.55), 1.0),
    ]
    glyph = GLYPHS.get(category)
    if glyph:
        layers.append((glyph, WHITE, 0.96))
    return layers


def _folder_layers(dark):
    back, front = _rgb("#E39B2C"), _rgb(COLORS["folder"])
    if dark:
        back, front = _mix(back, WHITE, 0.08), _mix(front, WHITE, 0.08)
    return [
        (lambda x, y: min(_box(x, y, 1.5, 3.0, 9.0, 9.0, 1.6), _box(x, y, 1.5, 5.0, 18.5, 17.5, 1.8)), back, 1.0),
        (lambda x, y: _box(x, y, 1.5, 7.6, 18.5, 17.5, 1.8), _gradient(_mix(front, WHITE, 0.25), front, 7.6, 16.6), 1.0),
    ]


def _checkbox_layers(mark, dark):
    x0, y0 = CHECK_LEFT, (HEIGHT - CHECK_SIZE) / 2
    x1, y1 = x0 + CHECK_SIZE, y0 + CHECK_SIZE
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    accent = _rgb("#4FD1BE") if dark else _rgb("#0F7B6F")
    on_accent = _rgb("#0B2420") if dark else WHITE
    border = _rgb("#9AA9B3") if dark else _rgb("#6E7E88")
    if mark == "—":  # not selectable: a quiet dash instead of a box
        return [(lambda x, y: _stroke(x, y, [(cx - 3.5, cy), (cx + 3.5, cy)], 1.4), border, 0.75)]

    def box(x, y):
        return _box(x, y, x0 + 0.5, y0 + 0.5, x1 - 0.5, y1 - 0.5, 3.4)
    if mark == "☐":
        return [(box, _rgb("#16242A") if dark else WHITE, 0.6 if dark else 1.0),
                (lambda x, y: abs(box(x, y) + 0.6) - 0.6, border, 1.0)]
    layers = [(box, accent, 1.0)]
    if mark == "☑":
        check = [(cx - 3.8, cy + 0.1), (cx - 1.1, cy + 2.8), (cx + 3.9, cy - 2.6)]
        layers.append((lambda x, y: _stroke(x, y, check, 1.8), on_accent, 1.0))
    else:  # "▣": some of the folder's items are selected
        layers.append((lambda x, y: _stroke(x, y, [(cx - 3.6, cy), (cx + 3.6, cy)], 1.8), on_accent, 1.0))
    return layers


# Rasterizer and PNG encoder.

def _paint(pixels, layers, scale, offset_x, x_start, x_end):
    """Composite layers onto straight-alpha RGBA pixels [row][column] = [r, g, b, a]."""
    for row_index, row in enumerate(pixels):
        y = (row_index + 0.5) / scale
        for column in range(x_start, x_end):
            x = (column + 0.5) / scale - offset_x
            pixel = row[column]
            for distance, color, opacity in layers:
                if opacity <= 0:
                    continue
                coverage = 0.5 - distance(x, y) * scale
                if coverage <= 0:
                    continue
                alpha = min(1.0, coverage) * opacity
                rgb = color(x, y) if callable(color) else color
                old_alpha = pixel[3] / 255
                new_alpha = alpha + old_alpha * (1 - alpha)
                for channel in range(3):
                    pixel[channel] = round((rgb[channel] * alpha + pixel[channel] * old_alpha * (1 - alpha)) / new_alpha)
                pixel[3] = round(new_alpha * 255)


def icon_rgba(category, mark, dark=False, scale=1.0):
    """Pure, testable rendering: rows of (r, g, b, a) tuples at the given scale."""
    width, height = max(1, round(WIDTH * scale)), max(1, round(HEIGHT * scale))
    pixels = [[[0, 0, 0, 0] for _ in range(width)] for _ in range(height)]
    split = round(TYPE_COLUMN * scale)
    _paint(pixels, _checkbox_layers(mark, dark), scale, 0, 0, split)
    layers = _folder_layers(dark) if category == "folder" else _page_layers(category, dark)
    _paint(pixels, layers, scale, ICON_LEFT, split, width)
    return [[tuple(pixel) for pixel in row] for row in pixels]


def png_bytes(rows):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    height, width = len(rows), len(rows[0])
    raw = b"".join(bytes([0]) + bytes(value for pixel in row for value in pixel) for row in rows)
    return (bytes([137, 80, 78, 71, 13, 10, 26, 10])
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


class FileIcons:
    """Reuse a bounded number of images even for thousands of rows."""
    def __init__(self, master, dark=False, scale=1.0):
        self.master, self.dark, self.scale, self.cache = master, dark, scale, {}

    def get(self, name, kind, mark):
        key = (file_type(name, kind), mark)
        if key not in self.cache:
            data = base64.b64encode(png_bytes(icon_rgba(*key, self.dark, self.scale)))
            self.cache[key] = tk.PhotoImage(master=self.master, data=data, format="png")
        return self.cache[key]
