"""Downloads the CC0 texture sets the rooms use from Poly Haven (polyhaven.com) into textures/<name>/.

    python3 fetch_textures.py

Each set gets <name>_diff.jpg, <name>_rough.jpg, <name>_nor_gl.jpg (and _disp.jpg where the scene displaces it).
Already-downloaded files are skipped.
"""
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
TEXTURES = os.path.join(HERE, "textures")
AGENT = {"User-Agent": "quest-environments-builder"}

# name: (resolution, maps)
SETS = {
    # library
    "herringbone_parquet": ("4k", ("Diffuse", "Rough", "nor_gl")),
    "dark_wood": ("2k", ("Diffuse", "Rough", "nor_gl")),
    "lacquered_cherry_wood": ("2k", ("Diffuse", "Rough", "nor_gl")),
    "dark_paneled_wood": ("2k", ("Diffuse", "Rough", "nor_gl")),
    "leather_red_03": ("2k", ("Diffuse", "Rough", "nor_gl")),
    "brown_leather": ("2k", ("Diffuse", "Rough", "nor_gl")),
    "velour_velvet": ("2k", ("Diffuse", "Rough", "nor_gl")),
    "book_pattern": ("2k", ("Diffuse", "Rough", "nor_gl")),
    "marble_01": ("2k", ("Diffuse", "Rough", "nor_gl")),
    "wool_boucle": ("2k", ("Diffuse", "Rough", "nor_gl")),
    "quatrefoil_jacquard_fabric": ("2k", ("Diffuse", "Rough", "nor_gl")),
    # great hall
    "medieval_blocks_03": ("4k", ("Diffuse", "Rough", "nor_gl", "Displacement")),
    "monastery_stone_floor": ("4k", ("Diffuse", "Rough", "nor_gl", "Displacement")),
    "castle_wall_varriation": ("2k", ("Diffuse", "Rough", "nor_gl")),
    # starry room
    "flamed_black_veneer": ("2k", ("Diffuse", "Rough", "nor_gl")),
}
SUFFIX = {"Diffuse": "diff", "Rough": "rough", "nor_gl": "nor_gl", "Displacement": "disp"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as response:
        return response.read()


def main():
    total = 0
    for name, (resolution, maps) in SETS.items():
        folder = os.path.join(TEXTURES, name)
        os.makedirs(folder, exist_ok=True)
        files = None
        for kind in maps:
            path = os.path.join(folder, f"{name}_{SUFFIX[kind]}.jpg")
            if os.path.exists(path):
                continue
            if files is None:
                files = json.loads(get(f"https://api.polyhaven.com/files/{name}"))
            # Some sets come in colourways instead of one diffuse map: take the first.
            source = next(k for k in (kind, "coll1", "col1") if k in files)
            url = files[source][resolution]["jpg"]["url"]
            if not url.startswith("https://dl.polyhaven.org/"):
                sys.exit(f"Unexpected download location for {name}: {url}")
            data = get(url)
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
            total += len(data)
            print(f"{name} {kind} {resolution}: {len(data) / 1e6:.1f} MB", flush=True)
    print(f"Downloaded {total / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
