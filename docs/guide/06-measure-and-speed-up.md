# 6. Measure, don't guess: making it fast

**Goal:** learn how to find what's really slow, from the most instructive detour in the project. I got
it wrong twice before getting it right.

Files: [`VideoEncoder.swift`](../../mac/Sources/QuestDisplay/VideoEncoder.swift),
[docs/PERFORMANCE.md](../PERFORMANCE.md).

## The tools

1. **The status line.** Latency split into Mac, USB and Quest, every second (Chapter 4).
2. **A test that runs without the headset:** `--test-pattern` plus [`tools/fake_quest.py`](../../tools/fake_quest.py).
   It's repeatable and quick to iterate on.
3. **Small benchmark programs** that use the app's own encoder code directly, to try variations fast.

## The mystery: a ~11.5 ms "floor"

With everything working, the Mac's encode time sat at about **11.5 ms per frame**, whether the picture
was 1600 or 2560 wide. That seemed odd: the M3 Max's media engine should be faster. A short test showed
something interesting:

```
1600 wide, per second:  7.1  7.7  11.8  11.5  11.7  11.4 …   (fast for ~3 s, then slow)
```

### Wrong guess #1: "macOS saves power by slowing the encoder"

That pattern *looks* like power management: start fast, then settle at "just fast enough". So I tried
every knob that might keep the encoder fast:

- `RealTime` off
- "prioritize speed over quality"
- standard rate control instead of low-latency
- telling it to expect **240 fps**, so it thinks it needs to hurry

Expecting 240 fps looked like a win: **7.4 ms, steady!**

### Wrong guess #2: "the 240 fps trick works"

It didn't. Those tests ran for **10 seconds**. A **32-second** run showed the slowdown simply came later:

```
9.6 7.6 7.4 7.7 7.5 7.5 7.5 7.6 7.6 7.5 6.8 7.2 11.7 11.9 11.7 11.7 … (slow from ~12 s)
```

I also tried faking the timestamps (pretending frames came 4× faster): the same slowdown at ~12 s. I
concluded "11.5 ms is the hardware's steady state", wrote it in the README, and moved on. **That was
wrong,** and it took a different problem to show it.

### What was actually happening

Later, while testing full resolution, 3600×2338, latency climbed to **~109 ms** on continuous motion. The
encoder couldn't keep up with 60 fps at that size. But why 109 ms, instead of just a lower frame rate?

Because **frames were queuing inside VideoToolbox.** We called `encode()` for every captured frame. If
the encoder was still busy, VideoToolbox accepted the new frame anyway and lined it up. Each frame then
waited behind the ones before it, so the delay kept growing.

The same queue explains the "11.5 ms floor". At 60 fps, a short queue of one or two frames formed as
soon as the encoder slowed down slightly. What I'd measured was mostly **time spent waiting in line**,
not encoding.

### The fix: only the newest frame waits

Instead of queuing, the encoder keeps a single "next frame" slot. A newer frame **replaces** whatever is
waiting ([`VideoEncoder.swift`](../../mac/Sources/QuestDisplay/VideoEncoder.swift)):

```swift
func encode(_ pixelBuffer: CVPixelBuffer, ptsUs: UInt64, forceKeyFrame: Bool = false) {
    let start: Bool = lock.withLock {
        if busy {
            waiting = (pixelBuffer, ptsUs, forceKeyFrame || (waiting?.forceKeyFrame ?? false))   // replace, don't queue
            return false
        }
        busy = true
        return true
    }
    if start { submit(pixelBuffer, ptsUs: ptsUs, forceKeyFrame: forceKeyFrame) }
}

// In the encoder's output handler, once a frame is done:
private func encodeWaiting() {
    let next = lock.withLock { () -> (CVPixelBuffer, UInt64, Bool)? in
        guard let frame = waiting else { busy = false; return nil }
        waiting = nil
        return frame
    }
    if let next { submit(next.0, ptsUs: next.1, forceKeyFrame: next.2) }
}
```

The results:

| Stream | Before | After |
|---|---|---|
| 1600 wide | 12.3 ms | **5.7 ms** |
| 2560 wide | 14.1 ms | **12.5 ms** |
| 3600×2338 | 108.7 ms | **31.4 ms**, 43 fps in motion |

If the encoder can't keep up, the **frame rate drops** instead of the **delay growing**. For something
you interact with, that's always the right trade.

## Finding the real limit

With queuing out of the way, we could measure honestly how fast each size encodes. We used a benchmark
of continuously scrolling text (more realistic than the test pattern):

| Setup | fps | ms |
|---|---|---|
| HEVC 2560×1662 | 59 | 17 |
| HEVC 2880×1870 | 54 | 27 |
| HEVC 3600×2338 | 33 | 39 |
| H.264 3600×2338 | 35 | 37 |
| two encoders, one half-frame each | 26 | 39 |

- **Splitting the frame across two encoders made it slower.** VideoToolbox doesn't run separate
  sessions in parallel on this chip.
- **No setting gets native resolution to 60 fps.** That's why Chapter 10's answer is to change resolution
  between still and moving pictures.

## Test artifacts that fooled us

Measurement mistakes are as instructive as code mistakes. Three we hit:

1. **Too-short runs.** The "240 fps fix" only held for 12 seconds. **Measure steady state** by running
   for longer than whatever you suspect.
2. **A contaminated test.** One benchmark reported a Quest-side time of "3.2 ms" when the fake client
   always reports 2.0. The real headset app had connected to the test server instead of the fake one.
   **Check that your test is talking to what you think.**
3. **Two clocks.** A switch looked 350 ms late, but the fake client's clock had started 0.3 s after the
   Mac's pattern clock. Timed on one clock, the switch took 46 ms. **Compare times from the same clock.**

## Heat is a performance problem too

The Quest runs warm when it does work. Everything that cut its work also cut heat:

- **No frames for an unchanged screen.** ScreenCaptureKit skips them (Chapter 3).
- **Hardware decoding straight into a Surface or compositor layer:** no copies, no GPU pass.
- **Don't decode pixels nobody sees** (Chapter 5's 1600×1000 panel).
- **In the theater:** the app draws only a floor grid and two rays, at 80% resolution, and asks for
  power-saving CPU and GPU levels (Chapter 8).
- **The Wi-Fi radio stays out of it.** The cable does all the streaming work.

`scripts/quest-status.sh --watch` shows battery temperature and thermal throttling every 10 seconds, so
you can compare setups.

## ✅ Checkpoint

1. Temporarily change `encode()` to call `submit()` every time, with no waiting slot. Run the
   test pattern at `--quality native` with the fake Quest. Watch "Mac" latency grow second by second.
   Then put it back.
2. Run the same test for 5 seconds and for 30 seconds. Do the averages agree?

## The lessons

- **Measure end to end, on one clock, split by stage.**
- **Change one thing at a time, and run longer than you think you need.**
- **When a number looks like a hardware limit, check whether something is just waiting in line.**
- **Write down wrong conclusions and correct them.** [docs/PERFORMANCE.md](../PERFORMANCE.md) does.

Next: [7. Many screens and virtual desktops →](07-many-screens.md)
