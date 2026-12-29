"""Generates the application icon from resources/slowpoke.png.

Run from the repository root:
    py -3 -m scripts.make_icon
"""

from pathlib import Path

# Pillow is an optional tooling dependency (not part of the lint CI env);
# missing stubs are handled by the mypy PIL override in pyproject.toml.
try:
    from PIL import Image
except ImportError as err:  # the lint environment ships without Pillow
    raise SystemExit("Pillow is required for icon generation: py -3 -m pip install pillow") from err

ICON_SIZES = [16, 24, 32, 48, 64, 128, 256]


def make_icon(source: str, target: str) -> None:
    """Writes a multi-size .ico built from the given PNG source."""
    image = Image.open(source).convert("RGBA")
    side = min(image.size)
    left = (image.width - side) // 2
    top = (image.height - side) // 2
    square = image.crop((left, top, left + side, top + side))
    square.save(
        target,
        format="ICO",
        sizes=[(size, size) for size in ICON_SIZES],
    )


if __name__ == "__main__":
    target_path = Path("packaging/icons/dbcomparator.ico")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    make_icon("resources/slowpoke.png", str(target_path))
    print(f"Icon written to {target_path}")
