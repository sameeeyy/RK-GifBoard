"""Dessine l'icône : le coin du clavier, avec son écran et sa molette."""

from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).parent

image = Image.new("RGBA", (1024, 1024))
draw = ImageDraw.Draw(image)
draw.rounded_rectangle((40, 40, 984, 984), 200, fill="#DAD5E3")
draw.rounded_rectangle((120, 170, 700, 560), 60, fill="#15131C")
screen = Image.new("RGB", (512, 322), "#3A2380")
picture = ImageDraw.Draw(screen)
picture.ellipse((290, 60, 440, 210), fill="#FFB454")
picture.polygon([(0, 322), (0, 220), (150, 150), (330, 270), (512, 190), (512, 322)], fill="#17113A")
image.paste(screen, (154, 204))
draw.ellipse((740, 270, 920, 450), fill="#3B3550")
draw.line((830, 300, 830, 345), fill="#FFB454", width=26)
for x in (120, 388, 656):
    draw.rounded_rectangle((x, 660, x + 248, 880), 50, fill="#F4F1F8")
image.resize((256, 256), Image.Resampling.LANCZOS).save(HERE.parent / "rk_gifboard" / "ui" / "icon.png")
image.save(HERE / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
