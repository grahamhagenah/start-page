"""Make the moon the page lights for each night's phase: the near side as seen from Earth, from NASA's maps.

The maps are from NASA's Scientific Visualization Studio CGI Moon Kit (https://svs.gsfc.nasa.gov/4720), from
the Lunar Reconnaissance Orbiter: its colour mosaic (LROC WAC) for how bright the ground is, and its laser
altimeter's elevation (LOLA) for which way the ground faces. Both are projected onto the disc the near side
shows, and saved as one image the page reads pixel by pixel:

    red, green   which way the ground faces, sideways and up (with the slopes made steeper, so craters
                 still show at the size the page draws the moon)
    blue         how bright the ground is (its albedo)
    alpha        how much of the pixel is the moon, so its edge is smooth

The page then lights it for the night's phase. Run by hand, not by the build: it needs Pillow and NumPy,
which the build doesn't.

    python3 tools/make-moon.py               # downloads the maps; writes moon/moon.png
    python3 tools/make-moon.py --maps DIR    # with lroc_color_2k.jpg and ldem_4.tif already in DIR
"""
import sys
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
KIT = "https://svs.gsfc.nasa.gov/vis/a000000/a004700/a004720/"
COLOUR, ELEVATION = "lroc_color_2k.jpg", "ldem_4.tif"  # 2048x1024 sRGB; 1440x720 km above the mean radius
SIZE = 192  # px across: the page draws the moon at about 52 CSS px, so this is sharp on a 3x screen
SAMPLES = 4  # each pixel worked out at 4x4 points and averaged, for a smooth edge and no shimmer
RADIUS_KM = 1737.4
STEEPER = 6  # the slopes, made steeper: at this size the true ones would barely show


def maps(folder):
    """The two maps, from `folder` if given, or downloaded from NASA."""
    out = {}
    for name in (COLOUR, ELEVATION):
        if folder:
            path = Path(folder) / name
        else:
            path = ROOT / "cache" / name
            if not path.exists():
                path.parent.mkdir(exist_ok=True)
                print(f"downloading {name}", file=sys.stderr)
                request = urllib.request.Request(KIT + name, headers={"User-Agent": "start-page moon maker"})
                path.write_bytes(urllib.request.urlopen(request, timeout=120).read())
        out[name] = Image.open(path)
    return out[COLOUR], out[ELEVATION]


def sample(grid, lon, lat):
    """Bilinear sample of an equirectangular map (longitude 0 at its centre, north up) at lon, lat in radians."""
    h, w = grid.shape[:2]
    x = (lon / (2 * np.pi) + 0.5) * w - 0.5
    y = (0.5 - lat / np.pi) * h - 0.5
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - x0, y - y0
    x0, x1 = x0 % w, (x0 + 1) % w
    y0, y1 = np.clip(y0, 0, h - 1), np.clip(y0 + 1, 0, h - 1)
    top = grid[y0, x0] * (1 - fx) + grid[y0, x1] * fx
    bottom = grid[y1, x0] * (1 - fx) + grid[y1, x1] * fx
    return top * (1 - fy) + bottom * fy


def main():
    folder = sys.argv[sys.argv.index("--maps") + 1] if "--maps" in sys.argv else None
    colour, elevation = maps(folder)
    # How bright the ground is: the mosaic's luminance, in linear light
    rgb = np.asarray(colour.convert("RGB"), dtype=np.float64) / 255
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    albedo_map = linear @ [0.2126, 0.7152, 0.0722]
    height = np.asarray(elevation, dtype=np.float64)  # km
    # Slopes, per radian of longitude and of latitude
    h, w = height.shape
    d_lon = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) / (2 * 2 * np.pi / w)
    d_lat = (np.vstack([height[:1], height[:-2], height[-2:-1]]) - np.vstack([height[1:2], height[2:], height[-1:]]))
    d_lat = d_lat / (2 * np.pi / h)

    # The disc, finely: x right, y up, z toward Earth, in moon radii
    n = SIZE * SAMPLES
    edge = (np.arange(n) + 0.5) / n * 2 - 1
    x, y = np.meshgrid(edge, -edge)
    inside = x * x + y * y < 1
    z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
    lat, lon = np.arcsin(np.clip(y, -1, 1)), np.arctan2(x, z)

    albedo = sample(albedo_map, lon, lat)
    slope_east = sample(d_lon, lon, lat) / (RADIUS_KM * np.maximum(np.cos(lat), 0.05))
    slope_north = sample(d_lat, lon, lat) / RADIUS_KM
    # The ground's normal: the sphere's, tipped against the slope east and north
    east = np.stack([np.cos(lon), np.zeros_like(lon), -np.sin(lon)])
    north = np.stack([-np.sin(lat) * np.sin(lon), np.cos(lat), -np.sin(lat) * np.cos(lon)])
    normal = np.stack([x, y, z]) - STEEPER * (slope_east * east + slope_north * north)
    normal /= np.linalg.norm(normal, axis=0)

    def shrink(a):  # average each SAMPLES x SAMPLES block
        return a.reshape(SIZE, SAMPLES, SIZE, SAMPLES).mean(axis=(1, 3))

    cover = shrink(inside.astype(float))
    weight = np.maximum(cover, 1e-9)
    albedo = shrink(np.where(inside, albedo, 0)) / weight
    nx, ny = (shrink(np.where(inside, c, 0)) / weight for c in normal[:2])
    albedo = albedo / np.percentile(albedo[cover > 0.99], 99.5)  # the brightest ground to nearly full
    channels = [nx * 0.5 + 0.5, ny * 0.5 + 0.5, np.clip(albedo, 0, 1) ** (1 / 2.2), cover]
    out = np.round(np.stack(channels, axis=-1) * 255).astype(np.uint8)
    (ROOT / "moon").mkdir(exist_ok=True)
    Image.fromarray(out, "RGBA").save(ROOT / "moon" / "moon.png", optimize=True)
    print(f"wrote moon/moon.png, {SIZE}x{SIZE}", file=sys.stderr)


if __name__ == "__main__":
    main()
