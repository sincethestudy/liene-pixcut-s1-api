#!/usr/bin/env python3
"""
Generate PLT (plotter) cut path for the Liene PixCut S1.

Supports two modes:
  1. Contour detection from a PNG with transparency (requires Pillow + OpenCV)
  2. Simple rectangle cut for given dimensions (requires no dependencies)

Usage:
  python3 generate_plt.py input.png output.plt [--margin PIXELS]
  python3 generate_plt.py --rect W H output.plt [--margin PIXELS]
"""

import sys
import math

SCALE = 3.3866668
NORM = 1.01333


def pixel_to_plt(px, py):
    """Convert pixel coordinates to PLT plotter coordinates.

    Based on reverse engineering of parsePLTToStrings:
      screen_x = ((plt_b / 3.387) + 8) / 1.013
      screen_y = ((plt_a / 3.387) + 14) / 1.013

    Reverse:
      plt_a = (screen_y * 1.013 - 14) * 3.387
      plt_b = (screen_x * 1.013 - 8) * 3.387
    """
    plt_a = (py * NORM - 14.0) * SCALE
    plt_b = (px * NORM - 8.0) * SCALE
    return plt_a, plt_b


def contour_to_plt_string(contour_pixels):
    """Convert a list of (px, py) pixel coordinates to PLT commands.

    Format: U{a},{b} D{a},{b} ... D{first_a},{first_b}
    """
    a0, b0 = pixel_to_plt(contour_pixels[0][0], contour_pixels[0][1])
    parts = [f"U{int(round(a0))},{int(round(b0))}"]
    for px, py in contour_pixels:
        a, b = pixel_to_plt(px, py)
        parts.append(f"D{int(round(a))},{int(round(b))}")
    parts.append(f"D{int(round(a0))},{int(round(b0))}")
    return " ".join(parts)


def generate_plt(contours_pixels):
    """Generate full PLT string from list of contours."""
    header = "IN VER0.1.0 KP42"
    parts = [header]
    for contour in contours_pixels:
        if len(contour) >= 3:
            parts.append(contour_to_plt_string(contour))
    parts.append("U0,0 @")
    return " ".join(parts)


def image_to_contours(img_path, margin_px=10):
    """Extract contour points from image alpha channel."""
    from PIL import Image
    import numpy as np

    img = Image.open(img_path).convert("RGBA")
    w, h = img.size
    alpha = np.array(img)[:, :, 3]
    mask = (alpha > 128).astype(np.uint8) * 255

    try:
        import cv2
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        result = []
        for contour in contours:
            epsilon = 2.0 * cv2.arcLength(contour, True) / 1000.0
            approx = cv2.approxPolyDP(contour, epsilon, True)
            if len(approx) >= 3:
                points = [(int(p[0][0]), int(p[0][1])) for p in approx]

                if margin_px > 0:
                    cx = sum(x for x, y in points) / len(points)
                    cy = sum(y for x, y in points) / len(points)
                    expanded = []
                    for px, py in points:
                        dx, dy = px - cx, py - cy
                        dist = math.sqrt(dx * dx + dy * dy)
                        if dist > 0:
                            scale = (dist + margin_px) / dist
                            expanded.append((cx + dx * scale, cy + dy * scale))
                        else:
                            expanded.append((px, py))
                    result.append(expanded)
                else:
                    result.append(points)
        return result, w, h
    except ImportError:
        # Fallback without OpenCV: bounding box of non-transparent area
        ys, xs = np.where(mask > 0)
        if len(xs) == 0:
            return [], w, h
        x_min, x_max = int(xs.min()), int(xs.max())
        y_min, y_max = int(ys.min()), int(ys.max())
        x_min = max(0, x_min - margin_px)
        y_min = max(0, y_min - margin_px)
        x_max = min(w - 1, x_max + margin_px)
        y_max = min(h - 1, y_max + margin_px)
        rect = [(x_min, y_min), (x_max, y_min), (x_max, y_max), (x_min, y_max)]
        return [rect], w, h


def make_rectangle(w, h, margin=30):
    """Create a simple rectangle contour for the given image dimensions."""
    return [(margin, margin), (w - margin, margin),
            (w - margin, h - margin), (margin, h - margin)]


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage:")
        print("  python3 generate_plt.py input.png output.plt [--margin PIXELS]")
        print("  python3 generate_plt.py --rect 1200 2100 output.plt [--margin PIXELS]")
        sys.exit(1)

    margin = 10
    if "--margin" in sys.argv:
        idx = sys.argv.index("--margin")
        margin = int(sys.argv[idx + 1])

    if sys.argv[1] == "--rect":
        w, h = int(sys.argv[2]), int(sys.argv[3])
        output_path = sys.argv[4]
        contour = make_rectangle(w, h, margin)
        plt_data = generate_plt([contour])
        print(f"Rectangle cut: {w}x{h} with {margin}px margin")
    else:
        input_path = sys.argv[1]
        output_path = sys.argv[2]
        print(f"Loading image: {input_path}")
        contours, w, h = image_to_contours(input_path, margin)
        print(f"  Image size: {w}x{h}")
        print(f"  Found {len(contours)} contour(s)")
        if not contours:
            print("ERROR: No contours found. Make sure the image has transparency.")
            sys.exit(1)
        for i, c in enumerate(contours):
            print(f"  Contour {i}: {len(c)} points")
        plt_data = generate_plt(contours)

    with open(output_path, "w") as f:
        f.write(plt_data)

    import os
    print(f"\nPLT written: {output_path} ({os.path.getsize(output_path)} bytes)")
    print(f"Content: {plt_data[:200]}...")
