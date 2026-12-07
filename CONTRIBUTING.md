# Contributing

Thanks for helping! Bug reports, test results on other hardware, and pull requests are all welcome.

## Reporting a problem

Please include:

- Your Mac model and macOS version, and your headset and its Horizon OS version.
- What `quest-display` printed. For headset-side problems, the log too:
  ```bash
  adb logcat -d -s QuestDisplay QuestTheater AndroidRuntime
  ```
- Whether it happens with `--test-pattern` too.

Test reports from **Quest 3S, Quest Pro, Quest 2 and Intel Macs** are especially useful, since they're
untested so far.

## Working on it

- `scripts/run.sh --theater` builds both sides and runs them. See the README for the tools you need.
- **New to the code?** Start with the [step-by-step guide](docs/guide/README.md).
- **Test the Mac side without a headset** with [`tools/fake_quest.py`](tools/fake_quest.py) and
  `--test-pattern`. It speaks the protocol, reports latency, and saves the video for `ffprobe`.
- **Keep both sides in step.** The Mac and the Quest speak the protocol in
  [docs/PROTOCOL.md](docs/PROTOCOL.md). If you change a message, update both sides and that file.
- **Measure performance changes.** Include the status-line numbers before and after (and
  [docs/PERFORMANCE.md](docs/PERFORMANCE.md) if they change).
- **Match the surrounding code's style.** It uses short doc comments that say *why*, not what.

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
