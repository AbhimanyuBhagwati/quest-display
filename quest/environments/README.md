# Pre-rendered rooms

The theater's surroundings (**Cinema**, **Starry**, **Library** and **Great hall**) are built here as Blender
scenes and path-traced on the Mac with Cycles. Each is rendered once as a stereo 360° image pair (omni-directional
stereo, so it is 3D whichever way you look). That pair is resampled into six cube faces per eye and saved as two
JPEG atlases the headset shows as cube layers:

    quest/app/src/main/assets/environments/<name>/left.jpg, right.jpg

The headset only composites those two cube layers (about 1 ms of GPU time a frame; see `docs/PERFORMANCE.md`,
Rooms), so a room can be as detailed as you like and still run at 120 fps.

| Scene | What it is |
|---|---|
| `cinema.py` | A stadium-seated movie theater: 13 rows of velvet seats, walnut wainscot and damask walls, candle sconces, gold-trimmed curtains, a projection booth, and the Starry room's star ceiling. Rendered twice (see below). |
| `starry.py` | A black screening room: velvet panels, a polished black floor, and a fibre-optic star ceiling with a faint Milky Way. |
| `library.py` | A two-storey wood-panelled library: 11,000 books, a gallery, a marble fireplace, leather chairs, brass candle sconces, candelabra and a glass lantern roof open to the night sky. |
| `great_hall.py` | A castle hall: stone walls, tall leaded windows, long tables, banners, torches, hundreds of floating candles and a night-sky ceiling. |
| `test_pattern.py` | Labelled coloured walls, for checking the cube orientation on the headset. |

## Rendering

You need [Blender](https://www.blender.org/download/) (built with 5.2). `render.sh` looks for it in
`~/Applications/Blender.app`, or set `BLENDER=/path/to/Blender`. Textures are CC0 sets from
[Poly Haven](https://polyhaven.com). They aren't in the repository; fetch them once (about 200 MB):

```bash
python3 fetch_textures.py
```

Then render a room. The result goes straight into the app's assets:

```bash
./render.sh starry
```

At full quality (10240 × 5120 per eye, which makes 2560² cube faces, 512 samples) a room takes from under an
hour (Starry) to a few hours (Library, Great hall) on an M3 Max. While you work on a scene:

| Option | What it does |
|---|---|
| `--preview` | 3072 wide, 128 samples, a few minutes. Written to `build/` instead of the app. |
| `--crop u0,u1,v0,v1` | Renders only that part of the 360° image (fractions across and up) at full size, to judge detail. Writes `build/<name>_crop_L.png` / `_R.png`. |
| `--width N`, `--samples N` | Override the size or sample count. |
| `--no-denoise` | Turn the denoiser off, to see what it's hiding. |

### The Cinema's three passes

The Cinema is rendered in three passes, in this order:

```bash
./render.sh cinema --stars          # Starry's sky alone, everything else cut out in black (kept in build/)
./render.sh cinema                  # the room by candlelight, with the sky added (left.jpg, right.jpg)
./render.sh cinema --screen-light   # only the light of a white screen, everything else dark (screen_left.jpg, ...)
```

**The sky** is Starry's ceiling, copied exactly. `star_ceiling(scale=...)` grows the fibres and their spacing
with the ceiling's height, so at `scale = height / 2.35` every star is where it is in Starry, as seen from the
seat. The sky pass renders with Starry's look and exposure, so the stars come out exactly as Starry's do. It is
separate because Starry's high-contrast look would crush the dark tones the room lives in. The room pass adds it
in linear light before making the atlases (`render(add=...)`).

**The screen's light:** a real cinema is lit by its screen. The room and screen-light passes use Blender's
Standard view (no tone curve), so they are plain light and add up exactly.
While a picture plays on the big screen, the theater adds the second pair over the first as a cube layer
with an additive blend, scaled to the picture's level (`kScreenGlow` and `kScreenTint` in `cpp/theater.cpp`).
It fades in and out over about a third of a second. Any room can do this: the headset looks for
`screen_left.jpg` next to `left.jpg`.

## Conventions

- **Coordinates:** Blender's, with the viewer's eyes at the origin looking along +Y, Z up, and the floor
  1.25 m below (it matches the theater's floor). The screens float in front, so keep the area around +Y open.
- **Atlas layout:** 3 × 2 faces in OpenGL cube-map order (+X −X +Y / −Y +Z −Z), in OpenGL's texel order,
  so the headset uploads them without flipping. They look mirrored in an image viewer; that is expected.
- **Detail:** at 2560² faces a pixel is about 0.035°. Anything that should stay steady (stars, lettering)
  needs to be at least ~2 pixels across, or it shimmers as the headset resamples it.
- **Brightness:** the headset darkens near-black (see `docs/PERFORMANCE.md`, Brightness and colour) and the
  theater lifts it back, so judge a room on the headset, not on the Mac.
- `common.py` has the shared pieces: render set-up, materials (`pbr` for Poly Haven sets, `stars`,
  `night_sky`, flames and glows), the fibre-optic `star_ceiling`, geometry helpers (`box`, `tube`,
  `merged_mesh` for instancing) and the conversion to cube atlases.
- **Light is flame.** Rooms are lit by fire, candles and hidden washes, never lamps. `common.Candles` makes
  wax candles with a flame, a glow and a point light (`candle`). Fixtures holding them are `candle_sconce`
  (two or three arms, on a wall) and `candelabrum` (`arms=1` is a candlestick).

Adding a room: write `<name>.py`, render it, then give it a theme number and its folder name in `cpp/theater.cpp`
(`environmentName`) and a button in the Surroundings row of `TheaterMenu.kt`.

To open a room straight from a shell (1 Cinema, 2 Starry, 3 Library, 4 Great hall, 9 the test pattern once rendered),
without changing the room the theater remembers:

```bash
adb shell am start -n dev.questdisplay.receiver/.TheaterActivity --ei theme 2
```
