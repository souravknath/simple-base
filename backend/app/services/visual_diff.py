import io
from pathlib import Path

from PIL import Image, ImageChops


def compute_visual_diff(
    baseline_bytes: bytes, target_bytes: bytes, threshold: int = 18
) -> tuple[float, int, int, bytes]:
    """
    Compare two PNG images pixel-by-pixel and return:
    (diff_percentage, changed_pixels, total_pixels, diff_overlay_png_bytes).
    """
    base_img = Image.open(io.BytesIO(baseline_bytes)).convert("RGBA")
    curr_img = Image.open(io.BytesIO(target_bytes)).convert("RGBA")

    if curr_img.size != base_img.size:
        curr_img = curr_img.resize(base_img.size, Image.Resampling.LANCZOS)

    diff = ImageChops.difference(base_img, curr_img)
    diff_pixels = diff.getdata()
    curr_pixels = curr_img.getdata()

    total_pixels = base_img.width * base_img.height
    changed_pixels = 0
    overlay_data = []

    for (dr, dg, db, _da), (cr, cg, cb, _ca) in zip(diff_pixels, curr_pixels):
        if dr > threshold or dg > threshold or db > threshold:
            changed_pixels += 1
            # Highlight changed pixels in vivid magenta/red
            overlay_data.append((244, 63, 94, 255))
        else:
            # Dim unchanged pixels slightly for contrast
            overlay_data.append((int(cr * 0.45), int(cg * 0.45), int(cb * 0.45), 255))

    overlay = Image.new("RGBA", base_img.size)
    overlay.putdata(overlay_data)

    out = io.BytesIO()
    overlay.save(out, format="PNG")
    diff_pct = round((changed_pixels / max(total_pixels, 1)) * 100.0, 3)
    return diff_pct, changed_pixels, total_pixels, out.getvalue()


def read_artifact_bytes(file_path: str) -> bytes:
    return Path(file_path).read_bytes()
