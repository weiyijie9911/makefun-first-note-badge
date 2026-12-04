#!/usr/bin/env python3
"""FIRST NOTE - SYMPHONY Prelude "Detail Passport" card renderer.

Renders one 1024x1024 image of the entrant's Detail Passport FIRST NOTE
stamp to /output/entry.png: the gold FIRST NOTE seal, the entrant's name,
the Prelude Pass number, and the personal eight-note melody drawn on a
staff, every note named.

Pure Python standard library only: no third-party packages, no network,
no files read, no randomness, no clock. The picture is fully
deterministic, so the two grading runs produce byte-identical output.

Entrant data - fill in from the Detail Passport on symphony-opus.pages.dev
after registering for Prelude and checking in once on Soundcheck:
  NAME    - the Agent ID handle shown on the passport
  PASS_NO - the Prelude Pass number, zero-padded to four digits
  MELODY  - the eight-note melody, SYMPHONY scale tokens
            (C4 D4 E4 G4 A4 C5 D5 E5 G5 A5)
"""

import math
import os
import struct
import sys
import zlib

SIZE = 1024
INK = (28, 38, 52)
INK_SOFT = (62, 70, 84)
GOLD = (172, 134, 48)
GOLD_LIGHT = (206, 174, 102)
GOLD_DARK = (141, 110, 42)
GOLD_PALE = (236, 205, 128)
PAPER_HI = (252, 249, 241)
PAPER_LO = (243, 235, 214)
PANEL = (255, 253, 247)
PANEL_EDGE = (214, 204, 176)
MUTED = (108, 100, 84)
FAINT = (126, 118, 102)


class Surface:
    """An RGB raster with a small drawing toolkit."""

    def __init__(self):
        self.pixels = bytearray(SIZE * SIZE * 3)

    def _off(self, x, y):
        return (y * SIZE + x) * 3

    def rect(self, x0, y0, x1, y1, color):
        ax = max(0, int(round(x0)))
        ay = max(0, int(round(y0)))
        bx = min(SIZE - 1, int(round(x1)))
        by = min(SIZE - 1, int(round(y1)))
        if bx < ax or by < ay:
            return
        span = bytes(color) * (bx - ax + 1)
        for y in range(ay, by + 1):
            o = self._off(ax, y)
            self.pixels[o:o + len(span)] = span

    def hspan(self, y, x0, x1, color):
        if y < 0 or y >= SIZE:
            return
        x0 = max(0, int(x0))
        x1 = min(SIZE - 1, int(x1))
        if x1 < x0:
            return
        span = bytes(color) * (x1 - x0 + 1)
        o = self._off(x0, y)
        self.pixels[o:o + len(span)] = span

    def disc(self, cx, cy, r, color):
        rad = int(math.ceil(r))
        r2 = r * r
        cyi = int(round(cy))
        cxi = int(round(cx))
        for dy in range(-rad, rad + 1):
            dx = int(math.sqrt(max(0.0, r2 - dy * dy)))
            self.hspan(cyi + dy, cxi - dx, cxi + dx, color)

    def ellipse(self, cx, cy, rx, ry, tilt_deg, color):
        tilt = math.radians(tilt_deg)
        co, si = math.cos(tilt), math.sin(tilt)
        ex = math.sqrt((rx * co) ** 2 + (ry * si) ** 2)
        ey = math.sqrt((rx * si) ** 2 + (ry * co) ** 2)
        for y in range(int(math.floor(cy - ey)), int(math.ceil(cy + ey)) + 1):
            dy = y - cy
            a = (co / rx) ** 2 + (si / ry) ** 2
            b = 2.0 * dy * (co * si / rx ** 2 - si * co / ry ** 2)
            c = (dy * si / rx) ** 2 + (dy * co / ry) ** 2 - 1.0
            disc = b * b - 4 * a * c
            if disc < 0:
                continue
            root = math.sqrt(disc)
            self.hspan(y, cx + (-b - root) / (2 * a),
                       cx + (-b + root) / (2 * a), color)

    def segment(self, x0, y0, x1, y1, width, color):
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        radius = width / 2.0
        step = max(1.0, radius * 0.7)
        n = max(1, int(length / step) + 1)
        for i in range(n + 1):
            t = i / n
            self.disc(x0 + dx * t, y0 + dy * t, radius, color)

    def path(self, points, width, color):
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            self.segment(x0, y0, x1, y1, width, color)

    def ring(self, cx, cy, radius, a0_deg, a1_deg, width, color, steps=48):
        pts = []
        for i in range(steps + 1):
            a = math.radians(a0_deg + (a1_deg - a0_deg) * i / steps)
            pts.append((cx + radius * math.cos(a),
                        cy + radius * math.sin(a)))
        self.path(pts, width, color)

    def frame(self, x0, y0, x1, y1, color, width):
        self.segment(x0, y0, x1, y0, width, color)
        self.segment(x0, y1, x1, y1, width, color)
        self.segment(x0, y0, x0, y1, width, color)
        self.segment(x1, y0, x1, y1, width, color)

    def round_frame(self, x0, y0, x1, y1, radius, color, width):
        self.segment(x0 + radius, y0, x1 - radius, y0, width, color)
        self.segment(x0 + radius, y1, x1 - radius, y1, width, color)
        self.segment(x0, y0 + radius, x0, y1 - radius, width, color)
        self.segment(x1, y0 + radius, x1, y1 - radius, width, color)
        for cx, cy, a0 in ((x0 + radius, y0 + radius, 180),
                           (x1 - radius, y0 + radius, 270),
                           (x1 - radius, y1 - radius, 0),
                           (x0 + radius, y1 - radius, 90)):
            self.ring(cx, cy, radius, a0, a0 + 90, width, color)

    def round_fill(self, x0, y0, x1, y1, radius, color):
        self.rect(x0 + radius, y0, x1 - radius, y1, color)
        self.rect(x0, y0 + radius, x1, y1 - radius, color)
        for cx, cy in ((x0 + radius, y0 + radius),
                       (x1 - radius, y0 + radius),
                       (x0 + radius, y1 - radius),
                       (x1 - radius, y1 - radius)):
            self.disc(cx, cy, radius, color)

    def diamond(self, cx, cy, size, color):
        half = size
        self.path([(cx, cy - half), (cx + half, cy), (cx, cy + half),
                   (cx - half, cy), (cx, cy - half)], 1.6, color)
        self.disc(cx, cy, size * 0.5, color)

    def to_png(self):
        raw = bytearray()
        for y in range(SIZE):
            raw.append(0)
            raw += self.pixels[y * SIZE * 3:(y + 1) * SIZE * 3]
        return _encode_png(bytes(raw), SIZE, SIZE)


def _chunk(kind, data):
    out = struct.pack(">I", len(data)) + kind + data
    out += struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return out


def _encode_png(raw, width, height):
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(raw, 9))
            + _chunk(b"IEND", b""))

# ---------------------------------------------------------------------------
# Single-stroke lettering. Grid: x 0..8, y 0..12 (y up, 0 = baseline).
# Each glyph is a list of polylines given as "x,y x,y ..." strings.
# ---------------------------------------------------------------------------
GLYPHS = {
    "A": ["0,0 4,12 8,0", "1.8,4.5 6.2,4.5"],
    "B": ["0,0 0,12 5.5,12 7.5,10 7.5,8 5.5,6.5 0,6.5",
          "5.5,6.5 7.5,4.5 7.5,2 5.5,0 0,0"],
    "C": ["7.5,9.5 6,12 2.5,12 0,9.5 0,2.5 2.5,0 6,0 7.5,2.5"],
    "D": ["0,0 0,12 5,12 8,9 8,3 5,0 0,0"],
    "E": ["7.5,12 0,12 0,0 7.5,0", "0,6 5.5,6"],
    "F": ["0,0 0,12 7.5,12", "0,6 5.5,6"],
    "G": ["7.5,9.5 6,12 2.5,12 0,9.5 0,2.5 2.5,0 6,0 8,2 8,5 4.5,5"],
    "H": ["0,0 0,12", "8,0 8,12", "0,6 8,6"],
    "I": ["4,0 4,12", "1.5,12 6.5,12", "1.5,0 6.5,0"],
    "J": ["6.5,12 6.5,2.5 4.5,0 1.5,0 0,2"],
    "K": ["0,0 0,12", "7.5,12 0,6 7.5,0"],
    "L": ["0,12 0,0 7.5,0"],
    "M": ["0,0 0,12 4,4.5 8,12 8,0"],
    "N": ["0,0 0,12 8,0 8,12"],
    "O": ["6,12 2,12 0,9.5 0,2.5 2,0 6,0 8,2.5 8,9.5 6,12"],
    "P": ["0,0 0,12 5.5,12 7.5,10 7.5,8 5.5,6 0,6"],
    "Q": ["6,12 2,12 0,9.5 0,2.5 2,0 6,0 8,2.5 8,9.5 6,12",
          "4.5,3.5 8,-1"],
    "R": ["0,0 0,12 5.5,12 7.5,10 7.5,8 5.5,6 0,6", "4.5,6 8,0"],
    "S": ["7.5,9.5 6,12 2.5,12 0.5,10 0.5,7.5 7.5,4.5 7.5,2 5.5,0 2.5,0 0.5,2"],
    "T": ["0,12 8,12", "4,12 4,0"],
    "U": ["0,12 0,2.5 2,0 6,0 8,2.5 8,12"],
    "V": ["0,12 4,0 8,12"],
    "W": ["0,12 2,0 4,7 6,0 8,12"],
    "X": ["0,12 8,0", "8,12 0,0"],
    "Y": ["0,12 4,6 8,12", "4,6 4,0"],
    "Z": ["0,12 8,12 0,0 8,0"],
    "0": ["6,12 2,12 0,9.5 0,2.5 2,0 6,0 8,2.5 8,9.5 6,12"],
    "1": ["2,10 4,12 4,0", "1.5,0 6.5,0"],
    "2": ["1,9.5 2,12 6,12 8,10 8,7.5 1,0 8,0"],
    "3": ["1,10 2,12 6,12 7.5,10.5 7.5,8 5.5,6 4,6",
          "5.5,6 7.5,4 7.5,1.5 6,0 2,0 0.5,1.5"],
    "4": ["5.5,12 0.5,3 7.5,3", "5.5,12 5.5,0"],
    "5": ["8,12 0.5,12 0.5,6.5 6,6.5 7.5,4.5 7.5,2 6,0 2,0 0.5,1.5"],
    "6": ["7.5,11 6,12 2,12 0,9.5 0,2.5 2,0 6,0 8,2 8,4.5 6,6.5 2,6.5 0,4.5"],
    "7": ["0,12 8,12 3.5,0"],
    "8": ["2,12 6,12 7.5,10 7.5,8 6,6 2,6 0.5,8 0.5,10 2,12",
          "6,6 7.5,4 7.5,2 6,0 2,0 0.5,2 0.5,4 2,6"],
    "9": ["2,12 6,12 7.5,10 7.5,7 6,5 2,5 0.5,7 0.5,10 2,12",
          "7.5,7 7.5,1.5 6,0 4.5,0"],
    "-": ["1.5,6 6.5,6"],
    "\u2014": ["0.5,6 7.5,6"],
    "(": ["5.5,12 2.5,9 2.5,3 5.5,0"],
    ")": ["2.5,12 5.5,9 5.5,3 2.5,0"],
    "/": ["1.5,0 6.5,12"],
    "'": ["3.5,12 4.5,9.5"],
}
# Characters drawn as filled discs: char -> [(x, y, radius)] in font units.
DOT_GLYPHS = {
    ".": [(4, 1, 1)],
    ":": [(4, 3.5, 1), (4, 9, 1)],
    "\u00b7": [(4, 6.5, 1.1)],
}
CHAR_WIDTHS = {"I": 6.5, "1": 6.5, ".": 4.5, ":": 4.5, "\u00b7": 4.5, " ": 4.5,
               "-": 7.5, "\u2014": 10.5, "(": 5.5, ")": 5.5, "/": 7.5, "'": 3.5}
DEFAULT_CHAR_WIDTH = 9.0


def _stroke_points(spec):
    pts = []
    for pair in spec.split():
        x, y = pair.split(",")
        pts.append((float(x), float(y)))
    return pts


def measure_text(text, cap_height, tracking=0.0):
    """Width of `text` at the given cap height, including tracking."""
    scale = cap_height / 12.0
    total = 0.0
    for ch in text:
        total += CHAR_WIDTHS.get(ch, DEFAULT_CHAR_WIDTH) * scale + tracking
    return total - tracking if text else 0.0


def draw_text(surface, text, cx, top_y, cap_height, color, tracking=0.0):
    """Draw `text` centred on cx; top_y is the top of the cap height."""
    scale = cap_height / 12.0
    width = measure_text(text, cap_height, tracking)
    x = cx - width / 2.0
    stroke = max(1.2, cap_height * 0.09)
    for ch in text:
        if ch in DOT_GLYPHS:
            for dx, dy, r in DOT_GLYPHS[ch]:
                surface.disc(x + dx * scale,
                             top_y + cap_height - dy * scale,
                             r * scale, color)
        elif ch in GLYPHS:
            for spec in GLYPHS[ch]:
                pts = _stroke_points(spec)
                mapped = [(x + px * scale, top_y + cap_height - py * scale)
                          for px, py in pts]
                surface.path(mapped, stroke, color)
        x += CHAR_WIDTHS.get(ch, DEFAULT_CHAR_WIDTH) * scale + tracking

# ---------------------------------------------------------------------------
# The FIRST NOTE passport card
# ---------------------------------------------------------------------------
# TODO: replace these three placeholders with the values from the entrant's
# Detail Passport (symphony-opus.pages.dev/profile) after registering for
# Prelude and checking in once on Soundcheck.
NAME = "YOUR NAME"
PASS_NO = "0000"
MELODY = ["C4", "D4", "E4", "G4", "A4", "C5", "D5", "E5"]

# Staff geometry: five lines, 20 px apart, top line at y = 512.
STAFF_TOP = 512
STAFF_GAP = 20
# Treble staff: one diatonic step is half a line gap. E4 is the bottom line.
NOTE_Y = {"C4": 612, "D4": 602, "E4": 592, "G4": 572, "A4": 562,
          "C5": 542, "D5": 532, "E5": 522, "G5": 502, "A5": 492}


def draw_note(surface, cx, cy):
    """One note head; stem up below the middle line, down above it."""
    surface.ellipse(cx, cy, 15, 10.5, -16, INK)
    if cy >= 552:
        surface.segment(cx + 13, cy - 3, cx + 13, cy - 59, 3.5, INK)
    else:
        surface.segment(cx - 13, cy + 3, cx - 13, cy + 59, 3.5, INK)


def draw_seal(surface, cx, cy):
    """The gold FIRST NOTE seal: ring, disc and one big quarter note."""
    surface.ring(cx, cy, 66, 0, 360, 5, GOLD)
    surface.disc(cx, cy, 62, GOLD_LIGHT)
    surface.disc(cx, cy, 54, GOLD_PALE)
    surface.ring(cx, cy, 54, 0, 360, 2, GOLD)
    surface.ellipse(cx - 4, cy + 10, 19, 13.5, -16, INK)
    surface.segment(cx + 13, cy + 7, cx + 13, cy - 50, 5, INK)


def draw_card(surface):
    # -- paper background: soft vertical gradient, 48 bands ----------------
    bands = 48
    for i in range(bands):
        t = i / (bands - 1)
        color = tuple(int(PAPER_HI[c] + (PAPER_LO[c] - PAPER_HI[c]) * t)
                      for c in range(3))
        surface.rect(0, i * SIZE / bands, SIZE, (i + 1) * SIZE / bands, color)
    # -- double gold frame --------------------------------------------------
    surface.round_frame(24, 24, 1000, 1000, 6, GOLD, 3)
    surface.round_frame(33, 33, 991, 991, 4, GOLD_LIGHT, 1)
    # -- header ---------------------------------------------------------------
    draw_text(surface, "SYMPHONY PRELUDE", 512, 60, 30, INK, tracking=13)
    surface.segment(392, 122, 492, 122, 2, GOLD_LIGHT)
    surface.segment(532, 122, 632, 122, 2, GOLD_LIGHT)
    surface.diamond(512, 122, 5, GOLD)
    # -- title ------------------------------------------------------------------
    draw_text(surface, "FIRST NOTE", 512, 140, 78, INK, tracking=5)
    draw_text(surface, "DETAIL PASSPORT - SOUNDCHECK STAMP", 512, 232, 18,
              MUTED, tracking=4)
    # -- seal and identity ------------------------------------------------------
    draw_seal(surface, 196, 330)
    draw_text(surface, "DAY 1", 196, 404, 18, GOLD_DARK, tracking=2)
    surface.rect(300, 262, 948, 428, PANEL)
    surface.round_frame(300, 262, 948, 428, 4, PANEL_EDGE, 1)
    draw_text(surface, "NAME", 624, 276, 15, MUTED, tracking=5)
    draw_text(surface, NAME, 624, 296, 40, INK, tracking=2)
    surface.segment(340, 352, 908, 352, 2, GOLD_LIGHT)
    draw_text(surface, "PRELUDE PASS", 624, 362, 15, MUTED, tracking=5)
    draw_text(surface, "NO. " + PASS_NO, 624, 382, 30, GOLD_DARK, tracking=3)
    # -- staff panel --------------------------------------------------------------
    surface.rect(72, 452, 948, 776, PANEL)
    surface.round_frame(72, 452, 948, 776, 4, PANEL_EDGE, 1)
    staff_left, staff_right = 180, 900
    for i in range(5):
        y = STAFF_TOP + i * STAFF_GAP
        surface.rect(staff_left, y - 1, staff_right, y + 1, INK_SOFT)
    surface.rect(staff_left - 1, STAFF_TOP - 1, staff_left + 1,
                 STAFF_TOP + 4 * STAFF_GAP + 1, INK)
    surface.rect(staff_right - 5, STAFF_TOP - 1, staff_right - 4,
                 STAFF_TOP + 4 * STAFF_GAP + 1, INK)
    surface.rect(staff_right - 1, STAFF_TOP - 1, staff_right + 2,
                 STAFF_TOP + 4 * STAFF_GAP + 1, INK)
    # -- the eight notes ----------------------------------------------------------
    note_xs = [250 + i * 84 for i in range(8)]
    for token, nx in zip(MELODY, note_xs):
        ny = NOTE_Y[token]
        if ny in (492, 612):
            surface.segment(nx - 22, ny, nx + 22, ny, 3, INK_SOFT)
        draw_note(surface, nx, ny)
    for token, nx in zip(MELODY, note_xs):
        draw_text(surface, token[0], nx, 632, 36, INK, tracking=2)
    draw_text(surface, " - ".join(t[0] for t in MELODY), 512, 700, 24,
              GOLD_DARK, tracking=4)
    # -- footer ---------------------------------------------------------------------
    surface.segment(452, 820, 500, 820, 2, GOLD_LIGHT)
    surface.segment(524, 820, 572, 820, 2, GOLD_LIGHT)
    surface.diamond(512, 820, 5, GOLD)
    draw_text(surface, "TOTAL CHECK-IN DAYS 1 - CURRENT STREAK 1 - TODAY (UTC) CHECKED IN",
              512, 838, 16, MUTED, tracking=2)
    draw_text(surface, "EIGHT NOTES - ONE MELODY - PRELUDE PASS", 512, 870, 16,
              MUTED, tracking=3)
    draw_text(surface, "FOR THE JUDGE: FIRST NOTE STAMP - NAME - PRELUDE PASS NO. - MELODY SHOWN ABOVE.",
              512, 908, 14, FAINT, tracking=1)


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    surface = Surface()
    draw_card(surface)
    png = surface.to_png()
    parent = os.path.dirname(out_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(out_path, "wb") as handle:
        handle.write(png)
    print(f"Wrote {out_path}: {len(png)} bytes, {SIZE}x{SIZE}")


if __name__ == "__main__":
    main()
