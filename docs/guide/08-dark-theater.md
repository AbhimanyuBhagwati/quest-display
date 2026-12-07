# 8. The dark theater: OpenXR from scratch

**Goal:** an immersive VR room where each screen floats in the dark, and you can grab, move, resize and
curve it with controllers or hands.

This is the biggest chapter, because VR is a whole new layer:

- The room is **C++** using **OpenXR**
  ([`theater.cpp`](../../quest/app/src/main/cpp/theater.cpp),
  [`renderer.cpp`](../../quest/app/src/main/cpp/renderer.cpp),
  [`xmath.h`](../../quest/app/src/main/cpp/xmath.h)).
- It talks to **Kotlin** ([`TheaterActivity.kt`](../../quest/app/src/main/java/dev/questdisplay/receiver/TheaterActivity.kt),
  [`TheaterMenu.kt`](../../quest/app/src/main/java/dev/questdisplay/receiver/TheaterMenu.kt)), which still
  does the streaming from Chapter 5.

## Why not just put Quest windows in a dark room?

Quest windows are fine, but the system decides where they go and what's around them. For a theater we
want our own space: a black room, curved screens, our own controls. That means an **immersive app**,
and on the Quest, immersive apps are written against **OpenXR**, the Khronos standard VR API.

## OpenXR in ten minutes

| Concept | What it is |
|---|---|
| **Instance** | Your app's connection to the VR runtime. You choose *extensions* here. |
| **System** | The headset. |
| **Session** | A running VR experience. It moves through *states*: idle → ready → synchronized → visible → **focused** (you're wearing it and it has input). |
| **Space** | A coordinate system. `LOCAL` is fixed in the room, with the origin where your head started; `VIEW` follows your head. |
| **Swapchain** | A small ring of images you draw into and hand to the runtime. |
| **Frame loop** | `xrWaitFrame` (sleep until the next display refresh) → `xrBeginFrame` → draw → `xrEndFrame` (submit layers). |
| **Composition layers** | What you submit each frame: a *projection* layer (your 3D render, one view per eye), *quad* layers (flat rectangles in space), *cylinder* layers (curved), a *passthrough* layer (the cameras). The **compositor** blends them and applies lens correction. |

**The key design decision:**
- **Screens are layers, not things we render.** A quad or cylinder layer is sampled by the compositor
  directly at the display's full quality. That gives the sharpest text, the lowest latency, and no GPU
  work in our app.
- **We render only a faint floor grid and the controller rays.**

## Step 1: a VR activity in the same app

The manifest declares the theater as an immersive activity next to the 2D ones:

```xml
<activity android:name=".TheaterActivity" android:launchMode="singleTask"
          android:taskAffinity="dev.questdisplay.receiver.theater" …>
    <meta-data android:name="com.oculus.vr.focusaware" android:value="true" />
    <intent-filter>
        <action android:name="android.intent.action.MAIN" />
        <category android:name="com.oculus.intent.category.VR" />   <!-- immersive -->
    </intent-filter>
</activity>
```

The OpenXR **loader**, the library that finds the Quest's runtime, comes from Maven as an Android library
with *prefab* native packages. So CMake can find it like any installed library:

```kotlin
// app/build.gradle.kts
android { ndkVersion = "28.2.13676358"; externalNativeBuild { cmake { path = file("src/main/cpp/CMakeLists.txt") } }
          buildFeatures { prefab = true } }
dependencies { implementation("org.khronos.openxr:openxr_loader_for_android:1.1.63") }
```

```cmake
find_package(OpenXR REQUIRED CONFIG)
add_library(questtheater SHARED theater.cpp renderer.cpp)
target_link_libraries(questtheater OpenXR::openxr_loader EGL GLESv3 android log)
```

The manifest also needs the OpenXR permissions and `<queries>` entries, so the loader may look up the
runtime (see the file).

## Step 2: Kotlin ↔ C++ (JNI)

Kotlin declares `external` functions, and C++ implements them with specially named C functions:

```kotlin
private external fun nativeCreate(): Long                        // returns a pointer to the C++ Theater
private external fun nativeAddScreen(handle: Long, kind: Int, target: Int)
companion object { init { System.loadLibrary("questtheater") } }
```

```cpp
extern "C" JNIEXPORT jlong JNICALL
Java_dev_questdisplay_receiver_TheaterActivity_nativeCreate(JNIEnv* env, jobject self) {
    auto* theater = new Theater();
    env->GetJavaVM(&theater->vm);
    theater->activity = env->NewGlobalRef(self);
    theater->thread = std::thread([theater] { theater->run(); });   // the VR loop gets its own thread
    return reinterpret_cast<jlong>(theater);
}
```

**Calls in the other direction** use method IDs: C++ calls Kotlin with `env->CallVoidMethod(activity,
onScreenSurface_, id, kind, target, surface)`. For example, "here's a Surface for a new screen, please
start streaming into it". `javap -p` lists the exact Kotlin signatures to match
(`(IIILandroid/view/Surface;)V`).

**Threading.** Kotlin calls can arrive on any thread, but OpenXR belongs to the VR thread. So Kotlin's
requests become little lambdas in a mutex-protected queue (`post()`), which the VR thread runs at the
start of each frame.

## Step 3: start OpenXR

```cpp
// 1. Initialise the loader with Android's VM and activity.
XrLoaderInitInfoAndroidKHR loaderInfo{XR_TYPE_LOADER_INIT_INFO_ANDROID_KHR};
loaderInfo.applicationVM = vm;
loaderInfo.applicationContext = activity;
initializeLoader((XrLoaderInitInfoBaseHeaderKHR*)&loaderInfo);

// 2. Create the instance with the extensions we need (required) and would like (optional).
std::vector<const char*> extensions = {XR_KHR_ANDROID_CREATE_INSTANCE_EXTENSION_NAME,
                                       XR_KHR_OPENGL_ES_ENABLE_EXTENSION_NAME,
                                       XR_KHR_ANDROID_SURFACE_SWAPCHAIN_EXTENSION_NAME};
optional(XR_KHR_COMPOSITION_LAYER_CYLINDER_EXTENSION_NAME, hasCylinder_);   // curved screens
optional(XR_FB_PASSTHROUGH_EXTENSION_NAME, hasPassthrough_);                // see your room
// … then xrCreateInstance, xrGetSystem, EGL context, xrCreateSession, reference spaces
```

Every OpenXR structure starts with its type, `XrThing info{XR_TYPE_THING}`, with the rest zero-filled.
Almost every call returns an `XrResult`. The `XR()` macro in `theater.cpp` logs failures by name, which
made every bug below quick to find.

## Step 4: video straight into the compositor

This is the most important trick in the theater. The extension `XR_KHR_android_surface_swapchain` creates
a swapchain **and hands back an Android `Surface` for it:**

```cpp
XrSwapchainCreateInfo info{XR_TYPE_SWAPCHAIN_CREATE_INFO};
info.usageFlags = XR_SWAPCHAIN_USAGE_SAMPLED_BIT | XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT;
info.width = 1920;  info.height = 1200;          // format and count fields stay 0 (see the bug below)
jobject surface = nullptr;
createSurfaceSwapchain_(session_, &info, &screen.swapchain, &surface);
env_->CallVoidMethod(activity, onScreenSurface_, screen.id, kind, target, env_->NewGlobalRef(surface));
```

Kotlin starts the same `StreamClient` from Chapter 5 on that Surface. So **MediaCodec decodes straight
into a compositor layer**, and our code never touches a pixel. Each frame, we just submit the layer:

```cpp
XrCompositionLayerQuad layer{XR_TYPE_COMPOSITION_LAYER_QUAD};
layer.space = local_;
layer.subImage = {screen.swapchain, {{0, 0}, {screen.bufferWidth, screen.bufferHeight}}, 0};
layer.pose = pose(screen.center, screen.orientation);     // where it is in the room
layer.size = {screen.width, screen.height()};              // metres
```

Curved screens use `XrCompositionLayerCylinderKHR` instead: a radius, a central angle and an aspect
ratio.

The menu uses the same trick: a surface swapchain that Kotlin draws into with an ordinary Android
`Canvas` (`TheaterMenu.kt`). Clicks come back from C++ as pixel coordinates.

## Step 5: the frame loop and the layer stack

```cpp
xrWaitFrame(session_, &waitInfo, &frameState);       // sleeps until the next display refresh
xrBeginFrame(session_, &beginInfo);
// input, then render the floor grid + rays into the projection layer (one view per eye), then:
layers = { passthrough (if on), projection (floor + rays), screens…, handles, menu, cursors };
xrEndFrame(session_, &endInfo);
```

Order matters: **later layers are drawn on top.** The cursor goes last, so it's always visible.

The Quest accepts **16 layers at most** (`xrGetSystemProperties` → `maxLayerCount`). The code keeps room
for the menu and cursors, and adds screen handles only when there's space.

## Step 6: input with actions

OpenXR input is abstract. You create **actions** ("select", "grab", "aim pose") and *suggest* which
buttons drive them on each controller type:

```cpp
bind(selectAction_, "/user/hand/right/input/trigger/value");
bind(grabAction_,   "/user/hand/right/input/squeeze/value");
bind(aimAction_,    "/user/hand/right/input/aim/pose");
// … the same for the left hand, and "/interaction_profiles/ext/hand_interaction_ext" for hands:
bind(selectAction_, "/user/hand/right/input/pinch_ext/value");   // pinch = click
bind(grabAction_,   "/user/hand/right/input/grasp_ext/value");   // fist = grab
```

Each frame: `xrSyncActions`, read each action's state, and locate the aim pose as a ray (origin +
direction).

### Hit testing: what is the ray pointing at?

- **Flat screen:** intersect the ray with the screen's plane, then check the point is inside the
  rectangle.
- **Curved screen:** intersect the ray with a cylinder (a quadratic equation). The angle around the
  cylinder gives the horizontal position.

```cpp
float t = dot(s.center - origin, n) / dot(direction, n);   // distance along the ray to the plane
V3 p = origin + direction * t;
V3 local = rotate(qconj(s.orientation), p - s.center);     // into the screen's own coordinates
bool inside = fabs(local.x) <= s.width / 2 && fabs(local.y) <= s.height() / 2;
```

The hit also reports a **zone**: the body, a corner (resize) or the bar underneath (move). What happens
next depends on the zone:

| Grab where | Mode | While held |
|---|---|---|
| body or bar | **Move** | follows the ray and turns to face you. The stick pushes/pulls and resizes |
| a corner | **Resize** | width follows the pointer's distance from the centre |
| a screen the other hand already holds | **Two-hand** | width follows the distance between your hands |

Orientation uses quaternions. `facing(normal)` in `xmath.h` builds one that points a screen's front (+Z)
at you, using only yaw and pitch, so it never rolls.

## 🐛 Four bugs, and how each was found

**1. Creating the surface swapchain failed with `-1`.** The log said exactly which call failed:

```
E QuestTheater: createSurfaceSwapchain_(...) failed: -1        (XR_ERROR_VALIDATION_FAILURE)
```

I had filled in `sampleCount`, `faceCount`, `arraySize` and `mipCount` = 1, as for a normal swapchain.
For surface swapchains the producer (MediaCodec) decides the format, and Meta's runtime wants those
fields left at 0.

**2. The theater wouldn't launch.** Android's system log showed the reason:

```
ActivityLaunchInterceptorController: RequiresControllersLaunchInterceptor …
logDialogShown: dialogId=common_system_dialog_app_launch_blocked_controller_required
```

An immersive app that doesn't declare hand tracking is assumed to need controllers, and the controllers
were asleep. Declaring `oculus.software.handtracking` (`required="false"`) fixed it, and adding the
hand-interaction bindings made hands actually work.

**3. Everything was upside down.** You told us "upside down and the opposite". Asking a precise follow-up
question narrowed it to a **vertical mirror**, not a 180° turn.
- **Why:** Android surfaces store their first row at the **top**; OpenXR images start at the **bottom**,
  as OpenGL does.
- **The fix:** Meta's extension `XR_FB_composition_layer_image_layout`, with a vertical-flip flag
  chained onto the screen and menu layers.
- **"The opposite" came from the same bug.** Clicks were mapped onto the unflipped image, so they landed
  on the mirrored spot. The fix corrected both.

**4. "I can't move the screens, and they overlap."**
- **The input log explained the first part.** Each button press was logged (`right hand: trigger on
  screen`), and it showed you pressing the **trigger** on screens. That's how Quest windows work, but I'd
  only made the **grip** grab.
- **The fix:** Quest-style handles. Point at a screen and a bar appears under it, with brackets at the
  corners. Trigger *or* grip moves, and corners resize.
- **The overlap was placement math:** screens were fanned 38° apart, but each was about 47° wide. New
  screens now go in the nearest free gap around you, and **Arrange** lines them all up.

**Verifying without wearing the headset.** The Quest can take screenshots from adb, via its capture
service:

```bash
adb shell am startservice -n com.oculus.metacam/.capture.CaptureService -a TAKE_SCREENSHOT
# saved in /sdcard/Oculus/Screenshots/ — pull it, look, delete it
```

That's how we confirmed the flip fix and the handles. **Be careful:** a screenshot shows whatever is on
your screens, including private things. Delete it once you've checked.

## ✅ Checkpoint

```bash
scripts/run.sh --theater
adb logcat -s QuestTheater
# → Theater ready (cylinder 1, passthrough 1, layer settings 1, image layout 1, hands 1)
# → Session state 1 … 5            (5 = focused: you're wearing it)
# → right hand took screen 2 to move it
```

## Exercises

1. Add a new menu button that sets every screen to the same width. You'll need Kotlin (the menu), JNI (a
   new `external` function), and C++ (the command).
2. Make the floor grid brighter in `renderer.cpp`'s fragment shader. It's one number.
3. Why must the cursor layer come last? Move it before the screens and see.

Next: [9. Sound →](09-sound.md)
