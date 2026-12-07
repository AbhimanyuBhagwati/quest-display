"""The film's narration: what's said, and when. No bpy, no audio libraries: voice.py and mix.py both read it.

Times are seconds into the film (shots.py has the shots: opening 0–10, Cinema 9.5–17.5, Library 17–25,
Great hall 24.5–32.5, breakdown 32–42, atlas 41.5–50.5, end card 50–60). Every fact said is in the
project's README: Mac to Meta Quest 3 over USB-C, MIT licensed, rooms path-traced in Blender at 120 fps.
"""

# How the voice sounds (Qwen3-TTS VoiceDesign describes a voice in words; no real person's voice is used).
VOICE = ("A warm, friendly man in his late twenties with a light Indian English accent. He talks casually and "
         "sincerely, like telling a friend about something he built and is quietly proud of: relaxed pace, "
         "natural pauses, a smile in his voice, never salesy, never like an advert.")

# Which of voice.py's designed voices (build/audio/design/voice<N>.wav) speaks the lines.
DESIGN = 4

# (start, line). A line starts at its time and may run into the next shot.
LINES = [
    (0.6, "Hey, I'm Avi."),
    (1.8, "I work from everywhere, and I could never take my monitors with me."),
    (5.5, "So I built Quest Display."),
    (10.0, "It turns a Meta Quest 3 into monitors for your Mac, over the USB-C cable you already have."),
    (17.4, "I built it for my own work."),
    (19.3, "Writing code by the fire, in a library that doesn't exist."),
    (25.3, "And then, honestly? I started having way too much fun with it."),
    (33.0, "Every room is built in Blender and path-traced, with real light from every single candle."),
    (42.4, "It's rendered once, as a 3D, 360-degree image, so the headset just shows it, "
           "at a hundred and twenty frames a second."),
    (51.0, "And it's free, and open source. Take it, build your own rooms, make it yours."),
    (56.3, "I can't wait to see what you make."),
]

LENGTH = 60.0       # seconds: the film's length (shots.total() / shots.FPS)
