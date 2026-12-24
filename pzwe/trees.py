"""Where trees stand, by the heights of their crowns (sheets.crowns): the woods, and the trees one by one in yards, along streets and in fields.
A picture from the air is a few metres aside, more so where houses are high, so it is laid first so that no trees grow out of the roofs."""
from __future__ import annotations

import random

STEP = 2  # squares of the map in a pixel of the picture of the heights
LOW = 3  # metres: lower ones are bushes
FAR = 6  # pixels the picture may be aside
PATCH = 512  # pixels: the size of the places it is tried on, the most built-up ones
WOOD, PARK = .5, .75  # so much of the ground under crowns is a wood; between houses it takes more


def mask(high, low: int = LOW):
    return high.point([255 if v >= low else 0 for v in range(256)])


def _much(im) -> int:
    return sum(im.histogram()[128:])


def aside(high, homes: list) -> tuple[int, int]:
    """How far to move the picture (in its pixels) so that the fewest crowns lie on the roofs; homes: outlines in squares."""
    from PIL import Image, ImageChops, ImageDraw
    if len(homes) < 20:
        return 0, 0
    cells: dict = {}
    for ring in homes:
        cells.setdefault((int(ring[0][0]) // (PATCH * STEP), int(ring[0][1]) // (PATCH * STEP)), []).append(ring)
    tries = []
    for (i, j), some in sorted(cells.items(), key=lambda q: (-len(q[1]), q[0]))[:4]:
        roof = Image.new("L", (PATCH, PATCH), 0)
        pen = ImageDraw.Draw(roof)
        for ring in some:
            pen.polygon([(x / STEP - i * PATCH, y / STEP - j * PATCH) for x, y in ring], fill=255)
        tries.append((roof, mask(high.crop((i * PATCH - FAR, j * PATCH - FAR, (i + 1) * PATCH + FAR, (j + 1) * PATCH + FAR)))))
    got: dict = {}

    def on_roofs(dx, dy):
        if (dx, dy) not in got:
            got[dx, dy] = sum(_much(ImageChops.multiply(roof, tree.crop((FAR - dx, FAR - dy, FAR - dx + PATCH, FAR - dy + PATCH)))) for roof, tree in tries)
        return got[dx, dy]
    now, all_ = on_roofs(0, 0), sum(_much(roof) for roof, _ in tries)
    if now < .02 * all_:
        return 0, 0
    order = lambda q: (on_roofs(*q), q[0] ** 2 + q[1] ** 2, q)  # noqa: E731
    x, y = min(((i, j) for i in range(-FAR, FAR + 1, 2) for j in range(-FAR, FAR + 1, 2)), key=order)
    best = min(((i, j) for i in range(max(-FAR, x - 1), min(FAR, x + 1) + 1) for j in range(max(-FAR, y - 1), min(FAR, y + 1) + 1)), key=order)
    return best if on_roofs(*best) < .85 * now else (0, 0)


def moved(high, by: tuple[int, int]):
    """The picture moved by so many pixels, its edges empty."""
    return high.crop((-by[0], -by[1], high.width - by[0], high.height - by[1])) if any(by) else high


def woods(high, k: int, step: int, built, scale: float = 1):
    """A mask of k x k pixels of `step` squares: the woods and the groves; built: the same with the gardens of the houses."""
    from PIL import Image, ImageChops, ImageFilter
    side = k * step // STEP
    share = mask(high).crop((0, 0, side, side)).resize((k, k), Image.Resampling.BOX)
    near = lambda metres, least: share.filter(ImageFilter.BoxBlur(metres / scale / step)).point([255 if v >= least * 255 else 0 for v in range(256)])  # noqa: E731
    wood = ImageChops.multiply(near(8, WOOD), ImageChops.invert(built))
    return ImageChops.lighter(wood, ImageChops.multiply(near(16, PARK), built)).filter(ImageFilter.ModeFilter(3))


def single(high, skip, most: int, have: list, seed: int = 0) -> list[tuple[int, int]]:
    """The tops of the crowns, one square for each tree, not more than `most` and evenly everywhere.
    skip(x, y): no tree is wanted here; have: the trees already there, in squares."""
    from PIL import ImageChops, ImageFilter
    # the heights are whole metres, so a crown is flat on top: smoothed, it has one top, in its middle
    soft = high.point([min(255, v * 6) for v in range(256)]).filter(ImageFilter.GaussianBlur(.6))
    top = ImageChops.subtract(soft.filter(ImageFilter.MaxFilter(3)), soft).point([255] + [0] * 255)
    raw, tall, n = ImageChops.multiply(top, mask(high)).tobytes(), soft.tobytes(), high.width
    dice, spots, i = random.Random(seed), [], raw.find(255)
    while i >= 0:
        if not skip(i % n * STEP, i // n * STEP):
            spots.append((-tall[i], dice.random(), i))
        i = raw.find(255, i + 1)
    spots.sort()  # the highest first: a crown has its tree in the middle, not at its edge
    out: list = []
    for gap in (2, 3, 4, 5, 6, 8, 10, 13, 17):
        shut, out = bytearray(n * high.height), []

        def close(x, y):
            a, b = max(0, x - gap), min(n, x + gap + 1)
            for row in range(max(0, y - gap), min(high.height, y + gap + 1)):
                shut[row * n + a:row * n + b] = b"\1" * (b - a)
        for x, y in have:
            if 0 <= x < n * STEP and 0 <= y < high.height * STEP:
                close(int(x) // STEP, int(y) // STEP)
        for _, _, i in spots:
            if not shut[i]:
                out.append((i % n * STEP + dice.randrange(STEP), i // n * STEP + dice.randrange(STEP)))
                if len(out) > most:
                    break
                close(i % n, i // n)
        else:
            return out
    return out[:max(0, most)]
