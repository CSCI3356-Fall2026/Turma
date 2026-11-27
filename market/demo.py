"""Demo listing photos for `manage.py seed`, made in code: a soft two-tone square per category.

They're generated with Python's standard library (zlib + struct write a valid PNG), so there are
no downloaded photos, no copyright to track and no Pillow dependency. Real uploads replace them.
"""

import struct
import zlib

# (top, bottom) colors per category, from the Turma palette: maroon, gold, blue, green, bronze, violet.
CATEGORY_COLORS = {
    "Textbooks": ((0x8A, 0x1F, 0x2F), (0xB3, 0x40, 0x3A)),
    "Furniture": ((0x2F, 0x5D, 0x8A), (0x5B, 0x86, 0xB0)),
    "Bikes": ((0x2E, 0x6B, 0x4F), (0x5C, 0x9A, 0x77)),
    "Tickets": ((0xC9, 0x93, 0x1E), (0xE2, 0xB1, 0x3C)),
    "Electronics": ((0x5B, 0x3F, 0x8C), (0x86, 0x6C, 0xB3)),
    "Other": ((0x8C, 0x5A, 0x2B), (0xB8, 0x84, 0x52)),
}


def demo_png(category: str, size: int = 480, shade: int = 0) -> bytes:
    """A size×size PNG fading from the category's top color to its bottom color.
    `shade` (0, 1, 2…) darkens it a little, so a listing's extra photos aren't identical."""
    top, bottom = CATEGORY_COLORS.get(category, CATEGORY_COLORS["Other"])
    rows = []
    for y in range(size):
        t = y / (size - 1)
        rgb = bytes(max(0, round(a + (b - a) * t) - 14 * shade) for a, b in zip(top, bottom))
        rows.append(b"\x00" + rgb * size)  # filter byte 0, then one RGB triple per pixel

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)  # 8-bit RGB, no interlace
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")
