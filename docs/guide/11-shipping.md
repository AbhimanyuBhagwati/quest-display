# 11. Shipping it as open source

**Goal:** turn a working project on one Mac into something anyone can download and use, safely.

## 1. Check what you're about to publish

Before the first `git push`, look at exactly what would be committed:

```bash
git status --short
git ls-files --others --exclude-standard            # every file that would be added
```

This caught a real problem: `quest/app/.cxx/` (CMake's native build output, **full of local paths**)
wasn't ignored. The `.gitignore` covers:

- **Build output:** `mac/.build/`, `quest/app/build/`, `quest/app/.cxx/`, `dist/`.
- **Local settings:** `quest/local.properties`, which holds your SDK path.

Then scan for anything personal or secret:

```bash
git ls-files --others --exclude-standard -z | xargs -0 grep -n -I -i -E "/Users/|token|password|secret|api[_-]?key|@gmail"
```

Also check what your commits will show. `git config user.name` and `user.email` become public on every
commit.

## 2. Pick a license

Without a license, nobody can legally use your code. The common choices:

| License | In one line |
|---|---|
| **MIT** (chosen here) | Anyone can do anything with it, even sell it, as long as they keep your copyright notice |
| GPL-3.0 | Anyone can use it, but versions they *distribute* must also be open source |
| Apache-2.0 | Like MIT, plus an explicit patent grant |

MIT maximises adoption, which matched the goal: *give it away*.

## 3. Documentation for two audiences

- **[README.md](../../README.md) is for people who want to *use* it.** What it does and why, a 5-step
  quick start, how to use each feature, and troubleshooting written from real problems.
- **Engineers get [docs/PERFORMANCE.md](../PERFORMANCE.md), [docs/PROTOCOL.md](../PROTOCOL.md) and this
  guide.**
- **Contributors get [CONTRIBUTING.md](../../CONTRIBUTING.md).** What to include in a bug report, and the
  rule that the protocol doc changes with the protocol.
- **Be honest about limits:** "tested on Quest 3 + M3 Max; others untested", "uses a private macOS API",
  "not affiliated with Meta or Apple".

## 4. Make a release people can just download

Building from source needs about 3 GB of tools (Chapter 2). Most people won't do that, so the release
ships ready-made files:

```bash
(cd quest && ./gradlew assembleRelease)       # optimised Quest app (APK)
(cd mac && swift build -c release)            # the Mac program (Apple Silicon)
# bundle: quest-display + QuestDisplay.apk + start.sh + VERSION + LICENSE → quest-display-macos.zip
```

[`scripts/start.sh`](../../scripts/start.sh) turns this into one command for users. It:

1. **finds adb,** or explains how to install it;
2. **waits for "Allow USB debugging"** instead of failing;
3. **installs the Quest app** only when the bundled version differs from the installed one (`dumpsys
   package … versionName`);
4. **opens the tunnel,** launches the app, and starts the Mac program.

### macOS quarantine

Files downloaded in a browser get a `com.apple.quarantine` flag. Gatekeeper then blocks unsigned
command-line programs ("can't be opened"). `start.sh` clears the flag for `quest-display`:

```bash
xattr -d com.apple.quarantine quest-display 2>/dev/null || true
```

(`start.sh` itself runs fine, because `bash` is what's being executed.) The proper long-term fix is
signing and notarising with an Apple Developer ID. That's worth doing if the project grows.

### Test it like a stranger

Before publishing, the release was tested the way a new user would get it:

1. Unzip it fresh.
2. Mark every file quarantined, exactly as a browser download is:
   `xattr -w com.apple.quarantine "0083;…;Safari;" file`.
3. Run `./start.sh --theater`.

It installed the app on the Quest, cleared the quarantine, and started. **Test the thing users will get,
not the thing on your machine.**

## 5. Publish

The GitHub CLI does it all:

```bash
git branch -m master main
git add -A && git commit -m "Quest Display 0.1.0: …"
gh repo create AbhimanyuBhagwati/quest-display --public --source=. --remote=origin --push \
   --description "Use a Meta Quest 3 as monitors for your Mac over USB-C…"
gh repo edit AbhimanyuBhagwati/quest-display --add-topic meta-quest --add-topic macos …   # discoverability
gh release create v0.1.0 dist/quest-display-macos.zip dist/QuestDisplay.apk --title "Quest Display 0.1.0" --notes-file notes.md
```

**A note on the Quest app's signature.** Android apps are signed, and an update must use the same key as
the installed version. The release is signed with this Mac's development key, so future releases should
be built on the same Mac (or with the same key), or users will need to uninstall first.

## ✅ You made it

You've now seen every layer:

1. capturing a screen;
2. compressing it in hardware;
3. a protocol over a USB tunnel;
4. hardware decoding on Android;
5. measuring and fixing latency;
6. virtual displays;
7. an OpenXR VR app with its own input;
8. audio;
9. measured quality work;
10. a clean open-source release.

Some ideas to practise on: **Roadmap** in the [README](../../README.md#roadmap), plus the exercises at the
end of each chapter.

- **Easier:** a brightness slider in the theater menu (`XR_KHR_composition_layer_color_scale_bias`).
- **Medium:** remember where screens were placed, between sessions.
- **Harder:** use a Quest controller as the Mac's mouse. Send pointer positions back to the Mac, then post
  mouse events with `CGEvent` (needs Accessibility permission).

Also see: [Glossary and further reading →](glossary.md)
