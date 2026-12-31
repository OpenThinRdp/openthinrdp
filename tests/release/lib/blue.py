#!/usr/bin/env python3
"""Where the blue (primary) button of a screenshot is: blue.py <screen.ppm>, its middle in a QEMU tablet's units."""

import sys
from pathlib import Path

BLUE, NEAR, WIDE = (37, 99, 235), 12, 60  # #2563eb of kiosk/screens/style.css; only a button has them
TALL, FULL = 46, 0x7FFF

magic, size, _, pixels = Path(sys.argv[1]).read_bytes().split(b"\n", 3)
if magic != b"P6":
    sys.exit("not a PPM picture")
width, height = map(int, size.split())
found: list[tuple[int, int]] = []  # the ends of each long run of blue, not the dots of an icon
for y in range(height):
    start = 0
    for x in range(width + 1):
        at = 3 * (y * width + x)
        if x < width and all(abs(pixels[at + c] - BLUE[c]) <= NEAR for c in range(3)):
            continue
        if x - start >= WIDE:
            found += [(start, y), (x - 1, y)]
        start = x + 1
if not found:
    sys.exit("no blue button on the screen")
# the lowest one, a button under whatever else is blue above it (a countdown): as high as a button, no more
lowest = max(y for _, y in found)
across, down = zip(*(end for end in found if end[1] > lowest - TALL), strict=True)
print((min(across) + max(across)) // 2 * FULL // width, (min(down) + max(down)) // 2 * FULL // height)
