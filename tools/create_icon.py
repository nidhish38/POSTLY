"""Create multi-size Windows app icons from the supplied POSTLY brand artwork."""

from pathlib import Path

from PIL import Image, ImageDraw


def main() -> None:
    output = Path(__file__).resolve().parents[1] / "assets" / "postly.ico"
    logo_path = output.with_name("postly_logo.png")
    output.parent.mkdir(parents=True, exist_ok=True)
    size = 256
    image = Image.new("RGBA", (size, size), "#080311")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((3, 3, 253, 253), radius=36, fill="#10051c", outline="#a423ff", width=5)
    with Image.open(logo_path) as source:
        logo = source.convert("RGBA")
        logo.thumbnail((232, 155), Image.Resampling.LANCZOS)
    image.alpha_composite(logo, ((size - logo.width) // 2, (size - logo.height) // 2))
    image.save(output, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(output)


if __name__ == "__main__":
    main()
