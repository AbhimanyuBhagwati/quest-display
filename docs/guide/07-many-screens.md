# 7. Many screens and virtual desktops

**Goal:**
- Several streams at once, each in its own Quest window.
- A picker to choose them.
- **Virtual desktops:** extra Mac monitors that exist only in the headset.

Files:
- [`Session.swift`](../../mac/Sources/QuestDisplay/Session.swift) and
  [`Desktops.swift`](../../mac/Sources/QuestDisplay/Desktops.swift) on the Mac.
- [`VirtualDisplay.m`](../../mac/Sources/VirtualDisplay/VirtualDisplay.m): the Objective-C part.
- [`PickerActivity.kt`](../../quest/app/src/main/java/dev/questdisplay/receiver/PickerActivity.kt) and
  [`PickerClient.kt`](../../quest/app/src/main/java/dev/questdisplay/receiver/PickerClient.kt) on the Quest.

## One session per connection

Every connection from the Quest gets a `ClientSession` on the Mac. HELLO says what it's for:

- **picker** (kind 0): lists displays, adds and removes desktops, streams nothing.
- **display** (kind 2): streams one display, with its own capture and encoder.
- **audio** (kind 3): the Mac's sound (Chapter 9).

```swift
case .hello:
    self.kind = kind
    if kind == .control { log("Quest picker connected") }
    else if kind == .audio { Task { await self.startAudio() } }
    else { Task { await self.startStream(displayID: target == 0 ? CGMainDisplayID() : target) } }
```

**Concurrency, kept simple.** Callbacks arrive from many threads: capture, the encoder, the network. Each
session keeps all its state on **one serial dispatch queue**, and everything that touches the state hops
onto it:

```swift
private let queue = DispatchQueue(label: "session", qos: .userInteractive)
func send(_ frame: EncodedFrame) { queue.async { /* safe to touch framesInFlight, connection… */ } }
```

In Swift 6 terms the class is `@unchecked Sendable`, with a comment saying *why* it's safe: "state is
confined to `queue`". One queue per object is an easy rule to follow and to review.

## The picker, and one Quest window per screen

The picker asks for the display list every 2 seconds (LIST_DISPLAYS → DISPLAY_LIST) and shows a card for
each one. Tapping a card opens a `StreamActivity` in **its own Quest window**. The trick is Android
*document tasks*:

```kotlin
val intent = Intent(this, StreamActivity::class.java)
    .setData(Uri.parse("questdisplay://display/${display.id}"))   // a different URI per display…
    .putExtra(StreamActivity.EXTRA_TARGET, display.id)
    .addFlags(Intent.FLAG_ACTIVITY_LAUNCH_ADJACENT)
startActivity(intent)
```

```xml
<activity android:name=".StreamActivity" android:documentLaunchMode="intoExisting" … />
```

With `documentLaunchMode="intoExisting"`, **each distinct data URI becomes its own task**, which the
Quest shows as its own window. Opening the same display again brings its existing window forward
instead of making a copy. We checked it with adb:

```bash
adb shell dumpsys activity activities | grep -E "Task\{|mBounds"
# → one Task per window, each "mode=multi-window", with its own bounds
```

## Virtual desktops

macOS has no public API for "create a monitor". But there's a **private** one, `CGVirtualDisplay`, used
by apps like BetterDisplay and DeskPad. A virtual display looks exactly like a plugged-in monitor: it
shows in System Settings → Displays, windows can be dragged onto it, and the cursor moves across to it. We
capture its pixels like any other display and stream them.

### Calling a private API safely

The classes aren't in any public header, so the project **declares their interface** in Objective-C (as
DeskPad does) and **looks them up by name at runtime**:

```objc
@interface CGVirtualDisplay : NSObject
@property (readonly, nonatomic) unsigned int displayID;
- (instancetype)initWithDescriptor:(CGVirtualDisplayDescriptor *)descriptor;
- (BOOL)applySettings:(CGVirtualDisplaySettings *)settings;
@end

+ (BOOL)isSupported {
    return NSClassFromString(@"CGVirtualDisplay") && NSClassFromString(@"CGVirtualDisplayDescriptor") && …;
}
…
_display = [[NSClassFromString(@"CGVirtualDisplay") alloc] initWithDescriptor:descriptor];
```

`NSClassFromString` means nothing links against a private symbol. **If a future macOS removes the class,
creation returns nil instead of crashing**, and the app says desktops aren't available. That's the
responsible way to use a private API: check it's there, fail gracefully, and document the risk (the
README does).

Creating one takes three steps:

1. **A descriptor:** a name, the maximum pixel size, the physical size (so macOS picks sensible
   defaults), and vendor, product and serial numbers. A **stable serial number** makes macOS remember
   where you arranged that desktop.
2. **Settings:** one display mode, given **in points**. `hiDPI = 1` makes macOS render it at twice that
   in pixels (Retina), so a 1600×1000 desktop is drawn at 3200×2000 for sharp text.
3. **Keep the descriptor and settings alive** as long as the display. macOS applies them
   asynchronously, and if they're freed early the display comes up without a mode, listed but unusable.
   That was a real bug.

Desktops are then lined up to the right of the main display with `CGConfigureDisplayOrigin`, so moving
the cursor off the right edge reaches Desktop 2, then Desktop 3.

### A CoreGraphics caching quirk

Once a process has looked at the display list, CoreGraphics caches it, and **displays created later
don't appear in that process's `CGGetActiveDisplayList`**, even though other apps see them. The fix in
`Desktops.displays()` is to build the list from `CGGetOnlineDisplayList` plus each display's
`CGDisplayIsActive` flag, which stay current.

## 🐛 What went wrong: Ctrl-C crashed with a "trace trap"

Quitting printed `trace trap` instead of cleaning up. The crash report (in
`~/Library/Logs/DiagnosticReports/`) showed the exact line:

```
libdispatch  __DISPATCH_WAIT_FOR_QUEUE__
…            Desktops.onMain  →  Desktops.removeAll()
```

**The cause:**
- `removeAll()` ran its work with `DispatchQueue.main.sync`, but the Ctrl-C handler was *already running
  on the main queue*. A queue waiting for itself is a deadlock, and libdispatch traps on it.
- The code did check `Thread.isMainThread` first. But this program calls **`dispatchMain()`**, which
  retires the main thread and runs main-queue work on a worker thread. So "on the main queue" and "on the
  main thread" weren't the same thing, and the check said no.

**The fix:** tag the main *queue* and check for the tag:

```swift
private static let mainQueueKey: DispatchSpecificKey<Bool> = {
    let key = DispatchSpecificKey<Bool>()
    DispatchQueue.main.setSpecific(key: key, value: true)
    return key
}()

private func onMain<T>(_ work: () -> T) -> T {
    Thread.isMainThread || DispatchQueue.getSpecific(key: Self.mainQueueKey) == true
        ? work() : DispatchQueue.main.sync(execute: work)
}
```

After the fix, quitting with a desktop open exits with status 0 and removes the desktop.

**Lesson: crash reports name the exact line. Read them before theorising.**

## A process lesson: two people editing the same code

Midway through, a second session (a separate AI assistant) started editing the Mac side at the same
time, and moved the protocol from "one window per app" to "virtual desktops". Protocol version 3 appeared
while the Quest app still spoke version 2, and the build broke for a while. The fix was to **stop, ask
which direction to take**, and build on the new version rather than fight it.

That's why the protocol carries a **version number in HELLO** and the Mac refuses a mismatch with a clear
message ("The Quest app and the Mac app are different versions"), instead of misreading bytes. It's also
why [docs/PROTOCOL.md](../PROTOCOL.md) is kept up to date: it's the contract between the two halves.

## ✅ Checkpoint

```bash
mac/.build/release/quest-display --desktops 1 --list-displays
# → lists Main display and Desktop 2 (then removes it and exits)
```

In the headset: open the picker, tap **+ Add desktop**, then drag a Mac window off the right edge of your
screen onto it.

Next: [8. The dark theater: OpenXR from scratch →](08-dark-theater.md)
