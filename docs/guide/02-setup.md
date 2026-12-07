# 2. Setting up

**Goal:** a Mac that can build both sides, and a Quest that the Mac can talk to over USB.

## The tools, and why each one is needed

| Tool | Why | How to get it |
|---|---|---|
| Swift / Xcode command-line tools | Builds the Mac program | `xcode-select --install` |
| Homebrew | Installs everything else | [brew.sh](https://brew.sh) |
| adb (Android platform-tools) | Talks to the Quest over USB | `brew install --cask android-platform-tools` |
| JDK 17–21 | Runs Gradle, the Android build tool | e.g. `brew install --cask temurin@21` |
| Android SDK (platform 34, build-tools 34) | Compiles the Android app | `brew install --cask android-commandlinetools`, then `sdkmanager` |
| Android NDK r28c + CMake 3.31.6 | Compiles the C++ VR code (Chapter 8) | `sdkmanager "ndk;28.2.13676358" "cmake;3.31.6"` |

When `sdkmanager` installs into your Android SDK folder, pass it that folder:

```bash
sdkmanager --sdk_root=$HOME/Library/Android/sdk "platforms;android-34" "build-tools;34.0.0" \
  "ndk;28.2.13676358" "cmake;3.31.6"
echo "sdk.dir=$HOME/Library/Android/sdk" > quest/local.properties
```

You don't install Gradle yourself. The repository includes the **Gradle wrapper** (`quest/gradlew`),
which downloads the exact Gradle version the project needs: 8.11.1, which works with Android Gradle
Plugin 8.7. Pinning versions like this keeps a build working years later.

## The Quest is an Android device

The Quest runs **Horizon OS**, which is built on Android. That's what makes this project possible:

- We can install our own Android app on it: *sideloading*.
- **adb** gives us a command line on the headset, its logs, and network tunnels over USB.

But first the Quest has to let us in.

### Developer Mode

1. Create a free "organization" at [developer.meta.com](https://developer.meta.com/horizon/manage/organizations/).
   Meta requires one to unlock developer features.
2. In the **Meta Horizon** phone app, go to **Devices → your headset → Headset settings → Developer Mode**
   and switch it on.

### Allow USB debugging

Plug the Quest in, put it on, and you'll be asked **"Allow USB debugging?"**. The prompt shows a
fingerprint of your Mac's **adb key**: a key pair adb created in `~/.android/adbkey` the first time it
ran. Allowing it adds that key to the headset's trusted list. Tick **Always allow from this computer**,
or it asks again after every reconnect.

> ⚠️ There are two look-alike prompts. **"Allow access to data?"** is for file transfer (on the Mac it
> opens Android File Transfer). It is **not** the one that enables adb. We lost time on exactly this.

## adb in five commands

```bash
adb devices                    # is the Quest connected, and authorized ("device") or not ("unauthorized")?
adb shell getprop ro.product.model          # run a command on the Quest → "Quest 3"
adb logcat -s QuestDisplay QuestTheater     # stream the Quest's logs (our apps log under these tags)
adb install -r app.apk         # install (or update, -r) an app
adb reverse tcp:28200 tcp:28200             # the tunnel: Quest's localhost:28200 → the Mac's localhost:28200
```

`adb reverse` is the heart of the transport. Chapter 4 explains it.

[`scripts/quest-status.sh`](../../scripts/quest-status.sh) is a good example of reading useful facts
with adb: the USB link speed from `/sys/class/udc`, and the battery level and temperature from `dumpsys`.

## 🐛 What went wrong: adb kept crashing, and the prompt never stayed

**Symptom.** The Quest showed up as `unauthorized`, the "Allow USB debugging" prompt never appeared or
vanished, and every adb command printed `daemon not running; starting now`.

**How we found it.** adb runs a background *server*, and it writes a log. On a Mac that's
`$TMPDIR/adb.$UID.log`. Reading it showed the server dying over and over:

```
F adb : usb_libusb.cpp:157 Check failed: terminated_
--- adb starting (pid 84622) ---
```

Each crash dropped the USB connection, and with it the pending authorization request. So the prompt got
cancelled before anyone could press Allow.

**The fix.** adb has two USB backends on macOS: `libusb`, and the older native one. That adb version's
libusb backend crashes, so we switched it off:

```bash
export ADB_LIBUSB=0
```

It's in `~/.zshrc` and in every script. After that, the log showed `usb_osx.cpp` (the native backend)
and no more crashes.

**A second mistake made it worse.** To "help", we added a loop that re-sent the authorization request
every 20 seconds (`adb reconnect offline`). But re-sending resets the connection, which **closes a prompt
that's already showing**. We removed it, and instead asked for a replug while wearing the headset.

**Lessons:**
- **When a tool misbehaves, find its log before guessing.**
- **"Helpful" automation can fight the user.** Make sure it can't undo what they're in the middle of.

## ✅ Checkpoint

```bash
adb devices                                  # → <serial>   device
adb shell getprop ro.product.model           # → Quest 3
scripts/quest-status.sh                      # → link speed, battery, temperature
```

If it says `unauthorized`, see the Troubleshooting section of the main README.

Next: [3. Capturing and compressing the screen →](03-capture-and-encode.md)
