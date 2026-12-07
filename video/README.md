# Showcase film

A one-minute film of Quest Display, rendered in Blender from the theater's own rooms
(`quest/environments`), told by its maker over an original score.

| File | What it is |
|---|---|
| `quest-display-16x9.mp4` | 1920 × 1080, 24 fps, H.264, AAC stereo |
| `quest-display-4x5.mp4` | 1080 × 1350 (LinkedIn feed), 24 fps, H.264, AAC stereo |

## The shots

| | Shot | What happens |
|---|---|---|
| 1 | Opening (Starry) | Black. One star fades in, the sky spreads out from it, the title. The camera tilts down from the fibre-optic ceiling into the room, and the screens light up. |
| 2 | Cinema | Down the side aisle towards the big screen, past the candle sconces. The Mac's main screen is on the big screen and lights the room. |
| 3 | Library | Past the fire, rising to look over the screens at the reading table and its candelabra. |
| 4 | Great hall | From behind the screens, up through the floating candles. |
| 5 | Breakdown | One move across the Great hall, four ways: wireframe, clay, textures (the surfaces' albedo), path-traced light. |
| 6 | Atlas | The left and right eyes' 360° images curl into globes, square up into cubes, and open into the two cube atlases the headset loads (`left.jpg`, `right.jpg`), face for face. |
| 7 | End card | The measured numbers, over Starry's sky. |

Every flame flickers: its height and width, a little sway, and the light beside it follow the same noise, so
the light dims as the flame shrinks. The hearth's flames also rise and change shape.

The screens are the theater's: 1.2 m wide, 1.5 m from the viewer, side by side with 3° between them, as
**Arrange** lays them out. Like on the headset, they're only seen: they don't light the room or show in its
reflections. The Cinema's big screen does light its room, as the theater's screen-light pass does. The
desktops on them are drawn from scratch (`desktop.py`): no real apps, text or logos.

## The sound

All made on this Mac, nothing licensed or sent anywhere (`audio/`, run with `./render.sh audio`):

- **The story** (`audio/story.py`): eleven lines, each with the second it starts at, written to the shots:
  why it exists (working from everywhere, no monitors to carry), what it is, that it began as a tool for
  its maker's own work and became fun, how the rooms are made, and that it's free and open source.
- **The voice** (`audio/voice.py`): Qwen3-TTS (Apache 2.0) through mlx-audio. A voice is *designed* from a
  description in words (`story.VOICE`; it isn't anyone's real voice), four candidates are made, and
  `story.DESIGN` picks one; every line is then spoken by cloning that voice, three takes each. Whisper
  transcribes every take back, and a take that slurs or swaps a word isn't used.
- **The music** (`audio/score.py`): composed in code at 96 beats a minute, so a bar is exactly 60 frames
  and every cut, wipe and the end card land on a downbeat. Pads, a felt piano, a plucked arpeggio, a
  round bass, soft drums, in D major.
- **The effects** (`audio/sfx.py`): the first star's chime and the sky's glints, the screens powering on,
  the Library's fire, a whoosh with each breakdown wipe, the atlas folding and its faces clicking home.
- **The mix** (`audio/mix.py`): the music dips about 9 dB under every line; mastered to −14 LUFS with
  peaks under −1 dBTP. The stems are in `build/audio/stems/` if you'd rather mix it yourself.

To narrate it in your own voice, record the lines (`audio/story.py`), each starting at its second, as one
60-second WAV at `build/audio/voice.wav`, then remix and recut (minutes; nothing is rendered again):

```bash
build/audio-env/bin/python audio/mix.py && ./render.sh edit
```

For your own music instead of the score: `build/audio-env/bin/python audio/mix.py --music track.wav`.

## Rendering

You need Blender 5.2 and the rooms' textures (see `quest/environments/README.md`). Then:

```bash
./render.sh all
```

That renders everything into `build/` and cuts both films. It takes about a day on an M3 Max: the rooms are
path-traced at 512–768 samples, 1–4 minutes a frame. It resumes:
frames already rendered are kept, so you can stop it and run it again. One piece at a time:

| Command | What it does |
|---|---|
| `./render.sh test <shot> 1,96,192` | Test stills of a shot into `build/tests/`, with each one's time |
| `./render.sh shot <shot>` | Renders one shot's frames (`--first A --last B` for part of it) |
| `./render.sh desktop` | The screens' pictures |
| `./render.sh cards` | The words on screen |
| `./render.sh audio` | The voice, music, effects and mix (`build/audio/mix.wav`) |
| `./render.sh edit` | Cuts both films from whatever frames are there (`--draft`: 60% size; `--still N`: one frame; `--silent`) |

Shots: `opening cinema library great_hall breakdown atlas end`.

### Your name and a clip from the headset

The end card leaves room for both. Put your name under the numbers, and optionally a clip you recorded in
the headset beside them (16:9) or above them (4:5):

```bash
./render.sh cards --name "Your Name" --clip
./render.sh edit --clip ~/Movies/headset.mp4
```

Without `--clip`, the end card's words stay centred. The edit only takes minutes; the shots aren't
rendered again.

## How it's made

- **One render, two cuts.** Every shot is a 1920 × 1350 frame. The 16:9 cut shows the middle 1920 × 1080 of
  it and the 4:5 cut the middle 1080 × 1350, both at full resolution, so nothing is scaled. `FRAMING` in
  `edit.py` shifts the window for a shot if it needs it.
- **The rooms are the headset's.** `stage.load_room` runs a room's script from `quest/environments` with
  `common.render` swapped for a stand-in, so the film uses exactly the scenes the headset's images were made
  from, with their own exposure and look.
- `shots.py`: the frame rate, frame size and every shot's length. `room.py`: the room shots and their camera
  moves. `atlas.py`: the atlas shot. `cards.py`: the titles. `edit.py`: the cut. `stage.py`: shared pieces.
- Titles are set in Inter, the typeface that ships with Blender (SIL Open Font License).
