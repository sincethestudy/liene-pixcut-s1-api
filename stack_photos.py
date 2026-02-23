#!/usr/bin/env python3
"""
Stack multiple copies of a photo vertically for batch sticker printing,
and generate a matching PLT cut file with rectangle cuts for each copy.

Usage:
  python3 stack_photos.py input.jpg 3
  python3 stack_photos.py input.jpg 3 --output stacked.jpg --plt cuts.plt
  python3 stack_photos.py input.jpg 3 --width 1200 --margin 30
"""

import sys
import os

SCALE = 3.3866668
NORM = 1.01333


def pixel_to_plt(px, py):
    """Convert pixel coordinates to PLT plotter coordinates."""
    plt_a = (py * NORM - 14.0) * SCALE
    plt_b = (px * NORM - 8.0) * SCALE
    return int(round(plt_a)), int(round(plt_b))


def generate_stacked_plt(width, height_per_copy, num_copies, margin=30):
    """Generate PLT with rectangle cuts for each stacked copy."""
    parts = ["IN VER0.1.0 KP42"]
    for n in range(num_copies):
        y_offset = n * height_per_copy
        x0, y0 = margin, y_offset + margin
        x1, y1 = width - margin, y_offset + height_per_copy - margin
        a0, b0 = pixel_to_plt(x0, y0)
        a1, b1 = pixel_to_plt(x1, y1)
        parts.append(f"U{a0},{b0} D{a0},{b0} D{a1},{b0} D{a1},{b1} D{a0},{b1} D{a0},{b0}")
    parts.append("U0,0 @")
    return " ".join(parts)


def main():
    if len(sys.argv) < 3:
        print("Usage: python3 stack_photos.py <image> <copies> [options]")
        print("")
        print("Options:")
        print("  --output FILE   Output image path (default: <input>_stacked.jpg)")
        print("  --plt FILE      Output PLT path (default: <input>_stacked.plt)")
        print("  --width PX      Target width in pixels (default: 1200)")
        print("  --margin PX     Cut margin in pixels (default: 30)")
        sys.exit(1)

    input_path = sys.argv[1]
    num_copies = int(sys.argv[2])

    target_width = 1200
    margin = 30
    output_path = None
    plt_path = None

    i = 3
    while i < len(sys.argv):
        if sys.argv[i] == "--output":
            i += 1; output_path = sys.argv[i]
        elif sys.argv[i] == "--plt":
            i += 1; plt_path = sys.argv[i]
        elif sys.argv[i] == "--width":
            i += 1; target_width = int(sys.argv[i])
        elif sys.argv[i] == "--margin":
            i += 1; margin = int(sys.argv[i])
        i += 1

    base = os.path.splitext(input_path)[0]
    if output_path is None:
        output_path = f"{base}_x{num_copies}.jpg"
    if plt_path is None:
        plt_path = f"{base}_x{num_copies}.plt"

    from PIL import Image

    img = Image.open(input_path)
    w, h = img.size

    # Leave 5% padding on all sides so the image doesn't bleed to the edges
    pad_frac = 0.05
    img_w = int(target_width * (1 - 2 * pad_frac))
    pad_x = (target_width - img_w) // 2

    scale = img_w / w
    img_h = int(h * scale)
    pad_y = int(img_h * pad_frac)
    cell_h = img_h + 2 * pad_y  # each slot: pad + image + pad
    img = img.resize((img_w, img_h), Image.LANCZOS)

    if img.mode == "RGBA":
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[3])
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")

    new_w = target_width
    total_h = cell_h * num_copies
    composite = Image.new("RGB", (new_w, total_h), (255, 255, 255))
    for n in range(num_copies):
        composite.paste(img, (pad_x, n * cell_h + pad_y))

    composite.save(output_path, "JPEG", quality=95)
    print(f"Stacked image: {output_path} ({new_w}x{total_h}, {os.path.getsize(output_path)} bytes)")

    plt_data = generate_stacked_plt(new_w, cell_h, num_copies, margin)
    with open(plt_path, "w") as f:
        f.write(plt_data)
    print(f"Cut file: {plt_path} ({os.path.getsize(plt_path)} bytes)")
    print(f"\nTo print+cut:")
    print(f"  ./liene_print {output_path} --cut {plt_path}")


if __name__ == "__main__":
    main()
