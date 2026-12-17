"""Icon for PzWorldEditor.exe: an isometric tile with a basement shaft (drawn, no external art)."""
import sys
from pathlib import Path
from PIL import Image, ImageDraw

S = 256
im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
top = [(128, 40), (232, 96), (128, 152), (24, 96)]
d.polygon(top, fill=(63, 191, 106))
d.polygon([(24, 96), (128, 152), (128, 216), (24, 160)], fill=(39, 120, 66))
d.polygon([(128, 152), (232, 96), (232, 160), (128, 216)], fill=(28, 92, 50))
d.polygon([(128, 78), (166, 98), (128, 118), (90, 98)], fill=(22, 24, 28))  # the shaft
d.line([(128, 118), (128, 200)], fill=(232, 179, 61), width=6)
d.polygon([(110, 186), (146, 186), (128, 210)], fill=(232, 179, 61))
out = Path(sys.argv[1])
im.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print(out)
