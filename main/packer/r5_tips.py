# SPDX-License-Identifier: GPL-2.0-only

from pathlib import Path
import re

TIPS = ['Daylight faces', 'Backlit faces', 'Open shade', 'Red signs', 'Daylight streets', 'Sky and snow', 'Dusk portraits', 'Cloudy streets', 'Bright sun', 'Streets at dusk', 'Late afternoon', 'Neon at night', 'Afternoon light', 'Bold landscapes', 'Urban color', 'Studio objects', 'Sunlit coast', 'Indoor faces', 'Night portraits', '5247 woodwork', 'Studio light', 'Soft window', 'Overcast faces', 'Color at night', 'Street portraits', 'Silhouettes', 'Soft overcast', 'Architecture', 'Mist and faces', 'Stone textures', 'Brick and blue', 'Deep skies', 'Pale fabrics', 'Indoor weddings', 'Blue hour signs', 'Dry grass', 'Outdoor groups', 'Fluorescents', 'Spring greens', 'White lace', 'Alpine light', 'Autumn hills', 'Sea and cloud', 'Evening action', 'Soft daylight', 'Bright rims', 'Sunset windows', 'Mixed light', 'Fine textures', 'Street detail', 'Night music', 'Cloud layers', 'Sidelit stone', 'Sunlit lines', 'Soft portraits', 'Available light', 'Mist and rain', 'Window light', 'Old brick', 'Rainy pavement', 'Hard daylight']

# Keep the help title consistent with the selector. The help page has
# room for the full name of 5247, whose number also appears in its tip.
_rows = Path(__file__).resolve().parents[1] / "payload" / "src" / "r5_rows.inc"
HEADINGS = re.findall(r'^\s*\{\s*"([^"]+)"', _rows.read_text(encoding="utf-8"), re.M)
if len(HEADINGS) != len(TIPS) or HEADINGS.count("Eastman Color Neg. II 5247") != 1:
    raise ValueError("Film selector and help table do not match")
HEADINGS[HEADINGS.index("Eastman Color Neg. II 5247")] = "Eastman Color Negative II"
