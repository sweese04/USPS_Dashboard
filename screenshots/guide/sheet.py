"""Contact sheets of the guide's pages, for checking the layout: python sheet.py <first> <last> [cols] [scale]."""
import sys
import pypdfium2 as pdfium
from PIL import Image
first, last = int(sys.argv[1]), int(sys.argv[2])
cols = int(sys.argv[3]) if len(sys.argv) > 3 else 3
scale = float(sys.argv[4]) if len(sys.argv) > 4 else 0.9
doc = pdfium.PdfDocument("ChallengeX - Complete Guide.pdf")
last = min(last, len(doc))
ims = [doc[i - 1].render(scale=scale).to_pil() for i in range(first, last + 1)]
w, h = ims[0].size
rows = (len(ims) + cols - 1) // cols
sheet = Image.new("RGB", (cols * (w + 8), rows * (h + 8)), "#777")
for k, im in enumerate(ims):
    sheet.paste(im, ((k % cols) * (w + 8), (k // cols) * (h + 8)))
out = f"screenshots/guide/check/p{first:03d}-{last:03d}.png"
sheet.save(out)
print(out, sheet.size)
