from pathlib import Path

from PIL import Image, ImageDraw

from app.services.color_extractor import extract_colors_from_image, wcag_contrast_ratio


def test_color_extractor_white_dominant_logo_gets_chromatic_outline(tmp_path: Path):
    # Create an 800x310 RGBA transparent logo: mostly white text with red accent border
    logo = tmp_path / "logo.png"
    img = Image.new("RGBA", (800, 310), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 40, 760, 220], fill=(255, 255, 255, 255))
    draw.rectangle([40, 225, 760, 270], fill=(200, 30, 50, 255))
    img.save(logo)

    pair = extract_colors_from_image(logo, is_logo=True)
    assert pair.fill_rgba == [255, 255, 255, 255]
    # Outline should be reddish chromatic cluster (not white)
    assert pair.outline_rgba[0] > 150 and pair.outline_rgba[1] < 80
    assert len(pair.swatches) >= 2


def test_color_extractor_wcag_contrast_on_dark_logo(tmp_path: Path):
    logo = tmp_path / "dark_logo.png"
    img = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 380, 180], fill=(25, 45, 95, 255))
    img.save(logo)

    pair = extract_colors_from_image(logo, is_logo=True)
    fill_rgb = tuple(pair.fill_rgba[:3])
    out_rgb = tuple(pair.outline_rgba[:3])
    assert wcag_contrast_ratio(fill_rgb, out_rgb) >= 4.5
