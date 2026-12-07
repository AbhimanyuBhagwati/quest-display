// The theater: an immersive OpenXR room where each Mac window is a screen you can grab, move, resize and
// curve. Video never touches our GPU work: each screen is an Android-surface swapchain that the Kotlin decoder
// renders into directly, shown by the Quest compositor as a quad or cylinder layer (sharpest text, least
// power). The rooms around you are pre-rendered cube layers (environment.h); we draw only the dark room's floor
// grid (or the cinema, if it can't be shown pre-rendered) and the controller rays.
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <GLES2/gl2ext.h>
#include <android/asset_manager_jni.h>
#include <android/log.h>
#include <sys/system_properties.h>
#include <jni.h>
#include <unistd.h>

#define XR_USE_PLATFORM_ANDROID
#define XR_USE_GRAPHICS_API_OPENGL_ES
#include <openxr/openxr.h>
#include <openxr/openxr_platform.h>

#include <atomic>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "cinema.h"
#include "environment.h"
#include "renderer.h"
#include "xmath.h"

#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, "QuestTheater", __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "QuestTheater", __VA_ARGS__)

namespace {

bool check(XrResult result, const char* what) {
    if (XR_FAILED(result)) {
        LOGE("%s failed: %d", what, result);
        return false;
    }
    return true;
}
#define XR(call) check((call), #call)

constexpr float kPi = 3.14159265f;
constexpr int kPanelWidth = 1280, kPanelHeight = 940;       // menu, in pixels
constexpr float kPanelMetresWide = 0.62f;                    // menu, in metres
constexpr float kTabMetresWide = 0.16f;                      // minimized menu tab
constexpr int kCursorSize = 64;
constexpr float kFloorY = -1.25f;                            // seated: floor ~1.25 m below the eyes
constexpr float kScreenDistance = 1.5f;                      // where new screens go
constexpr float kScreenLift = 0.08f;                         // a little above eye level, menu below
constexpr float kScreenGap = 3.0f * 3.14159265f / 180;       // between screens side by side
constexpr float kMinWidth = 0.3f, kMaxWidth = 16.0f;         // metres (the cinema's screen is 11.5)
constexpr float kBarWidth = 0.24f, kBarHeight = 0.024f;      // the move bar under a screen
constexpr float kBarGap = 0.045f;                            // bottom edge → bar centre
constexpr float kCornerZone = 0.09f;                         // grab this close to a corner to resize
constexpr float kHandleSize = 0.07f;                         // corner bracket
constexpr int kBarPixelsWide = 256, kBarPixelsHigh = 32;
// Surroundings. Dark is drawn live; the rest are pre-rendered (quest/environments). The Cinema is drawn live only
// if it can't be shown pre-rendered.
constexpr int kThemeDark = 0, kThemeCinema = 1, kThemeStarry = 2, kThemeLibrary = 3, kThemeHall = 4, kThemeTest = 9;
const char* environmentName(int theme) {
    switch (theme) {
        case kThemeCinema: return "cinema";
        case kThemeStarry: return "starry";
        case kThemeLibrary: return "library";
        case kThemeHall: return "great_hall";
        case kThemeTest: return "test_pattern";
        default: return nullptr;
    }
}
// How bright the cinema takes the main screen to be on average, for the light it throws into the room (films
// average 10–20 % of white), and that light's colour (films run a little cool of the room's candlelight).
constexpr float kScreenGlow = 0.18f;
constexpr float kScreenTint[3] = {0.88f, 0.94f, 1.0f};

struct Screen {
    int id = 0;
    int kind = 0, target = 0;
    XrSwapchain swapchain = XR_NULL_HANDLE;
    jobject surface = nullptr;
    int bufferWidth = 1920, bufferHeight = 1200;
    V3 center;                    // middle of the screen surface
    Quat orientation{0, 0, 0, 1}; // +Z faces the viewer
    float width = 1.2f;           // metres (arc length when curved)
    float aspect = 16.0f / 10.0f;
    float radius = 1.6f;          // curvature radius when curved (≈ distance to the viewer)
    bool hasVideo = false;        // hidden until the first frame's size is known
    // On the cinema's big screen; where it was before, to go back to when you leave the cinema.
    bool staged = false;
    V3 homeCenter;
    Quat homeOrientation{0, 0, 0, 1};
    float homeWidth = 0, homeRadius = 0;
    float height() const { return width / aspect; }
    V3 normal() const { return rotate(orientation, {0, 0, 1}); }
};

enum class Target { None, Panel, Screen };
/// Where on a screen the ray is: the picture, a corner (drag to resize) or the bar underneath (drag to move).
enum class Zone { Body, Corner, Bar };
enum class Hold { Move, Resize, TwoHand };

struct Hand {
    XrPath path = XR_NULL_PATH;
    XrSpace aimSpace = XR_NULL_HANDLE;
    bool tracked = false;
    V3 origin, direction;
    Target target = Target::None;
    int screenId = -1;
    V3 hitPoint, hitNormal;
    float hitDistance = 0, u = 0, v = 0;
    int grabbedId = -1;
    float grabDistance = 0;
    V3 grabOffset;  // screen centre relative to the grab point, in screen space
    Hold hold = Hold::Move;
    float startWidth = 0, startReach = 0;  // resizing: the width, and the pointer's reach or hands' spread, at the start
    Zone zone = Zone::Body;
    bool select = false, grab = false, close = false, menu = false;
    XrVector2f stick{};
};

struct Hit {
    bool hit = false;
    float distance = 0, u = 0, v = 0;
    V3 point, normal;
    Zone zone = Zone::Body;
    float x = 0, y = 0;  // metres from the screen centre, along its width (arc) and height
};

class Theater {
public:
    JavaVM* vm = nullptr;
    jobject activity = nullptr;
    std::atomic<bool> quit{false};
    std::thread thread;

    void run();
    void post(std::function<void()> command) {
        std::lock_guard<std::mutex> lock(commandsMutex_);
        commands_.push_back(std::move(command));
    }

    // Called on the XR thread through post().
    void addScreen(int kind, int target);
    void closeScreen(int id);
    void setVideoSize(int id, int width, int height);
    void setPassthrough(bool on);
    void setCurved(bool on) {
        curved_ = on && hasCylinder_;
        notifyModes();
    }
    /// Display refresh rate: exactly `hz` if the headset takes it, else the closest it offers.
    void setRefreshRate(float hz);
    /// Text filter: super-sampling alone (smooth), or with the compositor's sharpening too (crisp).
    void setSharpen(bool on) {
        sharpen_ = on;
        notifyModes();
    }
    /// Colour: accurate (screens shown as the sRGB they are), or vivid (declared P3, so the compositor
    /// stretches them out to the panel's full gamut: more saturated colours, greys unchanged).
    void setVivid(bool on) {
        vivid_ = on;
        if (setColorSpace_) {
            XrResult result = setColorSpace_(session_, on ? XR_COLOR_SPACE_P3_FB : XR_COLOR_SPACE_REC709_FB);
            LOGI("Colour: %s (result %d)", on ? "vivid, screens declared P3" : "accurate, Rec.709", result);
        }
        notifyModes();
    }
    /// Lines all screens up side by side in front of the viewer, keeping their left-to-right order.
    void arrangeScreens();
    void setMenuExpanded(bool expanded) {
        panelExpanded_ = expanded;
        if (expanded) placePanel();
        notifyModes();
    }
    /// Surroundings: the dark room (a faint floor grid) or the cinema. Passthrough, when on, shows instead.
    void setTheme(int theme);

private:
    JNIEnv* env_ = nullptr;
    jmethodID onScreenSurface_{}, onScreenClosed_{}, onPanelSurface_{}, onPanelPointer_{}, onModes_{}, onXrExit_{};

    EGLDisplay display_ = EGL_NO_DISPLAY;
    EGLConfig config_ = nullptr;
    EGLContext context_ = EGL_NO_CONTEXT;
    EGLSurface pbuffer_ = EGL_NO_SURFACE;
    Renderer renderer_;
    Cinema cinema_;
    Environment environment_;
    jobject assetManager_ = nullptr;
    AAssetManager* assets_ = nullptr;
    bool cinemaBuilt_ = false, cinemaFailed_ = false, srgbEyes_ = false;
    bool liveCinema_ = false;  // the Cinema theme drawn live (it couldn't be shown pre-rendered)
    int theme_ = kThemeDark;
    // How much of the big screen's light the pre-rendered cinema shows: eases to kScreenGlow while a picture plays.
    float screenLight_ = 0;
    bool screenLightOn_ = false;
    // Where the cinema stands: its anchor (the viewer's seat, at eye level) and the way it faces.
    V3 cinemaOrigin_;
    float cinemaYaw_ = 0;
    int stageScreenId_ = -1;  // the screen put on the cinema's big screen

    XrInstance instance_ = XR_NULL_HANDLE;
    XrSystemId system_ = XR_NULL_SYSTEM_ID;
    XrSession session_ = XR_NULL_HANDLE;
    XrSpace local_ = XR_NULL_HANDLE, head_ = XR_NULL_HANDLE;
    XrSessionState state_ = XR_SESSION_STATE_UNKNOWN;
    bool running_ = false, exitRequested_ = false;

    bool hasCylinder_ = false, hasPassthrough_ = false, hasPerf_ = false, hasLayerSettings_ = false,
         hasHandInteraction_ = false, hasImageLayout_ = false, hasRefreshRate_ = false, hasColorScaleBias_ = false,
         hasCube_ = false;
    // The headset darkens everything it shows: measured, output ≈ 0.988 × input − 0.051 in linear light, so
    // anything under ~5 % of white turns black (macOS's dark greys among them). Screens get the inverse.
    float lift_ = 0.051f, gain_ = 1.012f;
    PFN_xrEnumerateDisplayRefreshRatesFB enumerateRefreshRates_ = nullptr;
    PFN_xrRequestDisplayRefreshRateFB requestRefreshRate_ = nullptr;
    PFN_xrGetDisplayRefreshRateFB getRefreshRate_ = nullptr;
    std::vector<float> refreshRates_;
    XrTime nextRefreshQuery_ = 0;
    bool hasColorSpace_ = false;
    float refreshRate_ = 0;
    bool sharpen_ = false;
    bool vivid_ = true;  // a little more saturation than exact: the panel is sRGB, the Mac's display is P3
    PFN_xrSetColorSpaceFB setColorSpace_ = nullptr;
    PFN_xrCreateSwapchainAndroidSurfaceKHR createSurfaceSwapchain_ = nullptr;
    PFN_xrCreatePassthroughFB createPassthrough_ = nullptr;
    PFN_xrCreatePassthroughLayerFB createPassthroughLayer_ = nullptr;
    PFN_xrPassthroughStartFB passthroughStart_ = nullptr;
    PFN_xrPassthroughPauseFB passthroughPause_ = nullptr;
    PFN_xrPassthroughLayerResumeFB passthroughLayerResume_ = nullptr;
    PFN_xrPassthroughLayerPauseFB passthroughLayerPause_ = nullptr;
    PFN_xrPerfSettingsSetPerformanceLevelEXT setPerformanceLevel_ = nullptr;

    struct Eye {
        XrSwapchain swapchain = XR_NULL_HANDLE;
        int width = 0, height = 0;
        std::vector<GLuint> framebuffers;
        GLuint depth = 0;  // one multisampled depth buffer, shared by the swapchain's images
    } eyes_[2];

    XrSwapchain cursorSwapchain_ = XR_NULL_HANDLE, barSwapchain_ = XR_NULL_HANDLE, cornerSwapchain_ = XR_NULL_HANDLE;
    uint32_t maxLayers_ = 16;
    XrSwapchain panelSwapchain_ = XR_NULL_HANDLE;
    jobject panelSurface_ = nullptr;
    V3 panelCenter_;
    Quat panelOrientation_{0, 0, 0, 1};
    bool panelExpanded_ = true;
    bool panelPlaced_ = false;
    bool panelHovered_ = false;

    XrPassthroughFB passthrough_ = XR_NULL_HANDLE;
    XrPassthroughLayerFB passthroughLayer_ = XR_NULL_HANDLE;
    bool passthroughOn_ = false;
    bool curved_ = false;

    XrActionSet actionSet_ = XR_NULL_HANDLE;
    XrAction aimAction_{}, selectAction_{}, grabAction_{}, stickAction_{}, menuAction_{}, closeAction_{},
        hapticAction_{};
    Hand hands_[2];

    std::vector<Screen> screens_;
    int nextScreenId_ = 1;
    V3 headPosition_{0, 0, 0};
    Quat headOrientation_{0, 0, 0, 1};
    XrTime lastTime_ = 0;

    std::mutex commandsMutex_;
    std::vector<std::function<void()>> commands_;

    bool initEgl();
    bool initXr();
    bool initSession();
    bool initActions();
    bool initSwapchains();
    void initPassthrough();
    void pollEvents();
    void frame();
    void updateInput(XrTime time, float dt);
    void updateHand(Hand& hand, int index, float dt);
    Hit hitScreen(const Screen& s, V3 origin, V3 direction) const;
    void holdScreen(Hand& hand, int index, Screen& s, float dt);
    void release(int index);
    void placeScreen(Screen& s);
    void placeAt(Screen& s, float yaw, float distance);
    float heading() const {
        V3 forward = rotate(headOrientation_, {0, 0, -1});
        return std::atan2(-forward.x, -forward.z);
    }
    /// Yaw of a point around the viewer, relative to where they're looking (positive = to the left).
    float yawOf(V3 point) const {
        V3 d = point - headPosition_;
        return std::remainder(std::atan2(-d.x, -d.z) - heading(), 2 * kPi);
    }
    /// Whether a screen is drawn curved: all of them when Curved is on, except the one on the pre-rendered
    /// cinema's screen, which is flat like the screen it covers.
    bool curved(const Screen& s) const {
        return curved_ && !(theme_ == kThemeCinema && !liveCinema_ && s.id == stageScreenId_);
    }
    /// A point on a screen, `x` along its width (arc length when curved) and `y` up from its centre.
    V3 screenPoint(const Screen& s, float x, float y) const {
        if (!curved(s)) return s.center + rotate(s.orientation, {x, y, 0});
        float a = x / s.radius;
        V3 axis = s.center + s.normal() * s.radius;
        return axis + rotate(s.orientation, {s.radius * std::sin(a), y, -s.radius * std::cos(a)});
    }
    /// The screen's orientation at `x` along it (turned with the curve when curved).
    Quat screenOrientation(const Screen& s, float x) const {
        return curved(s) ? qmul(s.orientation, qaxis({0, 1, 0}, -x / s.radius)) : s.orientation;
    }
    XrSwapchain staticImage(int width, int height, Renderer::Shape shape);
    Hit hitPanel(V3 origin, V3 direction) const;
    void placePanel();
    void haptic(int hand, float amplitude);
    void teardown();
    Screen* screen(int id) {
        for (auto& s : screens_)
            if (s.id == id) return &s;
        return nullptr;
    }
    void notifyModes() {
        env_->CallVoidMethod(activity, onModes_, passthroughOn_, curved_, panelExpanded_, refreshRate_, sharpen_, vivid_,
                             theme_);
    }
    void placeCinema();
    /// Builds the cinema to draw live, once. False if it can't be.
    bool buildLiveCinema();
    /// Turns the surroundings to face where the viewer looks, centred on them at eye level (where the
    /// pre-rendered rooms were seen from).
    void faceRoom() {
        cinemaYaw_ = heading();
        cinemaOrigin_ = headPosition_;
    }
    void putOnStage(Screen& s);
    bool onStage(const Screen& s) const;
    CinemaFrame cinemaFrame() const;
    /// World (LOCAL space) to the cinema's anchor space and back: a turn about the vertical, and an offset.
    V3 toCinemaDirection(V3 d) const {
        float c = std::cos(cinemaYaw_), s = std::sin(cinemaYaw_);
        return {c * d.x - s * d.z, d.y, s * d.x + c * d.z};
    }
    V3 toCinema(V3 world) const { return toCinemaDirection(world - cinemaOrigin_); }
    V3 fromCinema(V3 a) const {
        float c = std::cos(cinemaYaw_), s = std::sin(cinemaYaw_);
        return cinemaOrigin_ + V3{c * a.x + s * a.z, a.y, -s * a.x + c * a.z};
    }
    M4 cinemaModel() const {
        float c = std::cos(cinemaYaw_), s = std::sin(cinemaYaw_);
        return {{c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, cinemaOrigin_.x, cinemaOrigin_.y, cinemaOrigin_.z, 1}};
    }
    /// The menu, or its small tab when minimized (sitting where the menu's bottom edge was).
    float panelWidth() const { return panelExpanded_ ? kPanelMetresWide : kTabMetresWide; }
    float panelHeight() const { return panelWidth() * kPanelHeight / kPanelWidth; }
    V3 panelPosition() const {
        if (panelExpanded_) return panelCenter_;
        float drop = (kPanelMetresWide * kPanelHeight / kPanelWidth - panelHeight()) / 2;
        return panelCenter_ - rotate(panelOrientation_, {0, 1, 0}) * drop;
    }
};

// ---------------------------------------------------------------------------------------------------------
// Setup

bool Theater::initEgl() {
    display_ = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    eglInitialize(display_, nullptr, nullptr);
    const EGLint attributes[] = {EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8,
                                 EGL_DEPTH_SIZE, 0, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT_KHR,
                                 EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_NONE};
    EGLint count = 0;
    if (!eglChooseConfig(display_, attributes, &config_, 1, &count) || count == 0) {
        LOGE("No EGL config");
        return false;
    }
    const EGLint contextAttributes[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    context_ = eglCreateContext(display_, config_, EGL_NO_CONTEXT, contextAttributes);
    const EGLint pbufferAttributes[] = {EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE};
    pbuffer_ = eglCreatePbufferSurface(display_, config_, pbufferAttributes);
    if (!eglMakeCurrent(display_, pbuffer_, pbuffer_, context_)) {
        LOGE("eglMakeCurrent failed");
        return false;
    }
    return renderer_.init();
}

bool Theater::initXr() {
    PFN_xrInitializeLoaderKHR initializeLoader = nullptr;
    xrGetInstanceProcAddr(XR_NULL_HANDLE, "xrInitializeLoaderKHR",
                          reinterpret_cast<PFN_xrVoidFunction*>(&initializeLoader));
    XrLoaderInitInfoAndroidKHR loaderInfo{XR_TYPE_LOADER_INIT_INFO_ANDROID_KHR};
    loaderInfo.applicationVM = vm;
    loaderInfo.applicationContext = activity;
    if (!initializeLoader || !XR(initializeLoader(reinterpret_cast<XrLoaderInitInfoBaseHeaderKHR*>(&loaderInfo))))
        return false;

    uint32_t count = 0;
    xrEnumerateInstanceExtensionProperties(nullptr, 0, &count, nullptr);
    std::vector<XrExtensionProperties> available(count, {XR_TYPE_EXTENSION_PROPERTIES});
    xrEnumerateInstanceExtensionProperties(nullptr, count, &count, available.data());
    auto has = [&](const char* name) {
        for (auto& e : available)
            if (strcmp(e.extensionName, name) == 0) return true;
        return false;
    };

    std::vector<const char*> extensions = {XR_KHR_ANDROID_CREATE_INSTANCE_EXTENSION_NAME,
                                           XR_KHR_OPENGL_ES_ENABLE_EXTENSION_NAME,
                                           XR_KHR_ANDROID_SURFACE_SWAPCHAIN_EXTENSION_NAME};
    for (const char* required : extensions)
        if (!has(required)) {
            LOGE("Missing required extension %s", required);
            return false;
        }
    auto optional = [&](const char* name, bool& flag) {
        flag = has(name);
        if (flag) extensions.push_back(name);
    };
    optional(XR_KHR_COMPOSITION_LAYER_CYLINDER_EXTENSION_NAME, hasCylinder_);
    optional(XR_FB_PASSTHROUGH_EXTENSION_NAME, hasPassthrough_);
    optional(XR_EXT_PERFORMANCE_SETTINGS_EXTENSION_NAME, hasPerf_);
    optional(XR_FB_COMPOSITION_LAYER_SETTINGS_EXTENSION_NAME, hasLayerSettings_);
    optional(XR_EXT_HAND_INTERACTION_EXTENSION_NAME, hasHandInteraction_);
    optional(XR_FB_COMPOSITION_LAYER_IMAGE_LAYOUT_EXTENSION_NAME, hasImageLayout_);
    optional(XR_FB_DISPLAY_REFRESH_RATE_EXTENSION_NAME, hasRefreshRate_);
    optional(XR_FB_COLOR_SPACE_EXTENSION_NAME, hasColorSpace_);
    optional(XR_KHR_COMPOSITION_LAYER_COLOR_SCALE_BIAS_EXTENSION_NAME, hasColorScaleBias_);
    optional(XR_KHR_COMPOSITION_LAYER_CUBE_EXTENSION_NAME, hasCube_);
    std::string all;
    for (auto& e : available) all += std::string(e.extensionName) + " ";
    LOGI("OpenXR extensions on this headset: %s", all.c_str());

    XrInstanceCreateInfoAndroidKHR androidInfo{XR_TYPE_INSTANCE_CREATE_INFO_ANDROID_KHR};
    androidInfo.applicationVM = vm;
    androidInfo.applicationActivity = activity;
    XrInstanceCreateInfo createInfo{XR_TYPE_INSTANCE_CREATE_INFO};
    createInfo.next = &androidInfo;
    strncpy(createInfo.applicationInfo.applicationName, "Quest Display Theater", XR_MAX_APPLICATION_NAME_SIZE - 1);
    createInfo.applicationInfo.applicationVersion = 1;
    createInfo.applicationInfo.apiVersion = XR_API_VERSION_1_0;
    createInfo.enabledExtensionCount = static_cast<uint32_t>(extensions.size());
    createInfo.enabledExtensionNames = extensions.data();
    if (!XR(xrCreateInstance(&createInfo, &instance_))) return false;

    XrSystemGetInfo systemInfo{XR_TYPE_SYSTEM_GET_INFO};
    systemInfo.formFactor = XR_FORM_FACTOR_HEAD_MOUNTED_DISPLAY;
    if (!XR(xrGetSystem(instance_, &systemInfo, &system_))) return false;

    auto load = [&](const char* name, auto& function) {
        xrGetInstanceProcAddr(instance_, name, reinterpret_cast<PFN_xrVoidFunction*>(&function));
    };
    load("xrCreateSwapchainAndroidSurfaceKHR", createSurfaceSwapchain_);
    if (hasPassthrough_) {
        load("xrCreatePassthroughFB", createPassthrough_);
        load("xrCreatePassthroughLayerFB", createPassthroughLayer_);
        load("xrPassthroughStartFB", passthroughStart_);
        load("xrPassthroughPauseFB", passthroughPause_);
        load("xrPassthroughLayerResumeFB", passthroughLayerResume_);
        load("xrPassthroughLayerPauseFB", passthroughLayerPause_);
    }
    if (hasPerf_) load("xrPerfSettingsSetPerformanceLevelEXT", setPerformanceLevel_);
    if (hasRefreshRate_) {
        load("xrEnumerateDisplayRefreshRatesFB", enumerateRefreshRates_);
        load("xrRequestDisplayRefreshRateFB", requestRefreshRate_);
        load("xrGetDisplayRefreshRateFB", getRefreshRate_);
    }

    PFN_xrGetOpenGLESGraphicsRequirementsKHR getRequirements = nullptr;
    load("xrGetOpenGLESGraphicsRequirementsKHR", getRequirements);
    XrGraphicsRequirementsOpenGLESKHR requirements{XR_TYPE_GRAPHICS_REQUIREMENTS_OPENGL_ES_KHR};
    return getRequirements && XR(getRequirements(instance_, system_, &requirements));
}

bool Theater::initSession() {
    XrGraphicsBindingOpenGLESAndroidKHR binding{XR_TYPE_GRAPHICS_BINDING_OPENGL_ES_ANDROID_KHR};
    binding.display = display_;
    binding.config = config_;
    binding.context = context_;
    XrSessionCreateInfo createInfo{XR_TYPE_SESSION_CREATE_INFO};
    createInfo.next = &binding;
    createInfo.systemId = system_;
    if (!XR(xrCreateSession(instance_, &createInfo, &session_))) return false;
    XrSystemProperties properties{XR_TYPE_SYSTEM_PROPERTIES};
    XrSystemColorSpacePropertiesFB colorProperties{XR_TYPE_SYSTEM_COLOR_SPACE_PROPERTIES_FB};
    if (hasColorSpace_) properties.next = &colorProperties;
    if (XR(xrGetSystemProperties(instance_, system_, &properties)))
        maxLayers_ = properties.graphicsProperties.maxLayerCount;
    if (hasColorSpace_) {
        xrGetInstanceProcAddr(instance_, "xrSetColorSpaceFB", reinterpret_cast<PFN_xrVoidFunction*>(&setColorSpace_));
        XrResult result = setColorSpace_ ? setColorSpace_(session_, XR_COLOR_SPACE_REC709_FB) : XR_ERROR_FUNCTION_UNSUPPORTED;
        LOGI("Colour: headset native space %d; screens shown as Rec.709 (sRGB) -> %d", colorProperties.colorSpace, result);
    }

    XrReferenceSpaceCreateInfo spaceInfo{XR_TYPE_REFERENCE_SPACE_CREATE_INFO};
    spaceInfo.poseInReferenceSpace.orientation.w = 1;
    spaceInfo.referenceSpaceType = XR_REFERENCE_SPACE_TYPE_LOCAL;
    if (!XR(xrCreateReferenceSpace(session_, &spaceInfo, &local_))) return false;
    spaceInfo.referenceSpaceType = XR_REFERENCE_SPACE_TYPE_VIEW;
    if (!XR(xrCreateReferenceSpace(session_, &spaceInfo, &head_))) return false;

    return initActions() && initSwapchains();
}

bool Theater::initActions() {
    XrActionSetCreateInfo setInfo{XR_TYPE_ACTION_SET_CREATE_INFO};
    strcpy(setInfo.actionSetName, "theater");
    strcpy(setInfo.localizedActionSetName, "Theater");
    if (!XR(xrCreateActionSet(instance_, &setInfo, &actionSet_))) return false;

    xrStringToPath(instance_, "/user/hand/left", &hands_[0].path);
    xrStringToPath(instance_, "/user/hand/right", &hands_[1].path);
    XrPath handPaths[2] = {hands_[0].path, hands_[1].path};

    auto action = [&](XrAction& out, const char* name, XrActionType type) {
        XrActionCreateInfo info{XR_TYPE_ACTION_CREATE_INFO};
        strcpy(info.actionName, name);
        strcpy(info.localizedActionName, name);
        info.actionType = type;
        info.countSubactionPaths = 2;
        info.subactionPaths = handPaths;
        return XR(xrCreateAction(actionSet_, &info, &out));
    };
    if (!action(aimAction_, "aim", XR_ACTION_TYPE_POSE_INPUT) ||
        !action(selectAction_, "select", XR_ACTION_TYPE_BOOLEAN_INPUT) ||
        !action(grabAction_, "grab", XR_ACTION_TYPE_BOOLEAN_INPUT) ||
        !action(stickAction_, "stick", XR_ACTION_TYPE_VECTOR2F_INPUT) ||
        !action(menuAction_, "menu", XR_ACTION_TYPE_BOOLEAN_INPUT) ||
        !action(closeAction_, "close", XR_ACTION_TYPE_BOOLEAN_INPUT) ||
        !action(hapticAction_, "haptic", XR_ACTION_TYPE_VIBRATION_OUTPUT))
        return false;

    std::vector<XrActionSuggestedBinding> bindings;
    auto bind = [&](XrAction a, const char* path) {
        XrPath p;
        xrStringToPath(instance_, path, &p);
        bindings.push_back({a, p});
    };
    for (const char* side : {"left", "right"}) {
        std::string hand = std::string("/user/hand/") + side;
        bind(aimAction_, (hand + "/input/aim/pose").c_str());
        bind(selectAction_, (hand + "/input/trigger/value").c_str());
        bind(grabAction_, (hand + "/input/squeeze/value").c_str());
        bind(stickAction_, (hand + "/input/thumbstick").c_str());
        bind(hapticAction_, (hand + "/output/haptic").c_str());
    }
    bind(menuAction_, "/user/hand/left/input/menu/click");
    bind(closeAction_, "/user/hand/left/input/y/click");
    bind(closeAction_, "/user/hand/right/input/b/click");

    XrInteractionProfileSuggestedBinding suggested{XR_TYPE_INTERACTION_PROFILE_SUGGESTED_BINDING};
    xrStringToPath(instance_, "/interaction_profiles/oculus/touch_controller", &suggested.interactionProfile);
    suggested.countSuggestedBindings = static_cast<uint32_t>(bindings.size());
    suggested.suggestedBindings = bindings.data();
    if (!XR(xrSuggestInteractionProfileBindings(instance_, &suggested))) return false;

    // Hands: pinch clicks, a fist carries a screen (no thumbstick: resize with both hands instead).
    if (hasHandInteraction_) {
        bindings.clear();
        for (const char* side : {"left", "right"}) {
            std::string hand = std::string("/user/hand/") + side;
            bind(aimAction_, (hand + "/input/aim/pose").c_str());
            bind(selectAction_, (hand + "/input/pinch_ext/value").c_str());
            bind(grabAction_, (hand + "/input/grasp_ext/value").c_str());
        }
        xrStringToPath(instance_, "/interaction_profiles/ext/hand_interaction_ext", &suggested.interactionProfile);
        suggested.countSuggestedBindings = static_cast<uint32_t>(bindings.size());
        suggested.suggestedBindings = bindings.data();
        XR(xrSuggestInteractionProfileBindings(instance_, &suggested));
    }

    for (auto& hand : hands_) {
        XrActionSpaceCreateInfo spaceInfo{XR_TYPE_ACTION_SPACE_CREATE_INFO};
        spaceInfo.action = aimAction_;
        spaceInfo.subactionPath = hand.path;
        spaceInfo.poseInActionSpace.orientation.w = 1;
        if (!XR(xrCreateActionSpace(session_, &spaceInfo, &hand.aimSpace))) return false;
    }
    XrSessionActionSetsAttachInfo attach{XR_TYPE_SESSION_ACTION_SETS_ATTACH_INFO};
    attach.countActionSets = 1;
    attach.actionSets = &actionSet_;
    return XR(xrAttachSessionActionSets(session_, &attach));
}

bool Theater::initSwapchains() {
    uint32_t count = 0;
    xrEnumerateSwapchainFormats(session_, 0, &count, nullptr);
    std::vector<int64_t> formats(count);
    xrEnumerateSwapchainFormats(session_, count, &count, formats.data());
    int64_t format = GL_RGBA8;
    for (int64_t f : formats)
        if (f == GL_SRGB8_ALPHA8) format = f;

    srgbEyes_ = format == GL_SRGB8_ALPHA8;

    // Eyes: the recommended size with 4× multisampling and a depth buffer, for the cinema's fine edges (rows of
    // seats, steps, trim). On the Quest's tiled GPU the samples resolve on chip, so this costs little.
    auto textureMultisample = reinterpret_cast<PFNGLFRAMEBUFFERTEXTURE2DMULTISAMPLEEXTPROC>(
        eglGetProcAddress("glFramebufferTexture2DMultisampleEXT"));
    auto storageMultisample = reinterpret_cast<PFNGLRENDERBUFFERSTORAGEMULTISAMPLEEXTPROC>(
        eglGetProcAddress("glRenderbufferStorageMultisampleEXT"));
    const char* extensions = reinterpret_cast<const char*>(glGetString(GL_EXTENSIONS));
    GLint samples = 1;
    if (extensions && std::strstr(extensions, "GL_EXT_multisampled_render_to_texture") && textureMultisample &&
        storageMultisample) {
        glGetIntegerv(GL_MAX_SAMPLES_EXT, &samples);
        samples = std::min(samples, 4);
    }
    auto framebuffersFor = [&](Eye& eye) {
        uint32_t imageCount = 0;
        xrEnumerateSwapchainImages(eye.swapchain, 0, &imageCount, nullptr);
        std::vector<XrSwapchainImageOpenGLESKHR> images(imageCount, {XR_TYPE_SWAPCHAIN_IMAGE_OPENGL_ES_KHR});
        xrEnumerateSwapchainImages(eye.swapchain, imageCount, &imageCount,
                                   reinterpret_cast<XrSwapchainImageBaseHeader*>(images.data()));
        glGenRenderbuffers(1, &eye.depth);
        glBindRenderbuffer(GL_RENDERBUFFER, eye.depth);
        if (samples > 1) storageMultisample(GL_RENDERBUFFER, samples, GL_DEPTH_COMPONENT24, eye.width, eye.height);
        else glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, eye.width, eye.height);
        eye.framebuffers.resize(imageCount);
        glGenFramebuffers(imageCount, eye.framebuffers.data());
        for (uint32_t i = 0; i < imageCount; i++) {
            glBindFramebuffer(GL_FRAMEBUFFER, eye.framebuffers[i]);
            if (samples > 1)
                textureMultisample(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, images[i].image, 0, samples);
            else
                glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, images[i].image, 0);
            glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, eye.depth);
            GLenum status = glCheckFramebufferStatus(GL_FRAMEBUFFER);
            if (status != GL_FRAMEBUFFER_COMPLETE) LOGE("Eye framebuffer incomplete: 0x%x", status);
        }
    };

    xrEnumerateViewConfigurationViews(instance_, system_, XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO, 0, &count,
                                      nullptr);
    std::vector<XrViewConfigurationView> views(count, {XR_TYPE_VIEW_CONFIGURATION_VIEW});
    xrEnumerateViewConfigurationViews(instance_, system_, XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO, count, &count,
                                      views.data());
    for (int i = 0; i < 2; i++) {
        Eye& eye = eyes_[i];
        eye.width = static_cast<int>(views[i].recommendedImageRectWidth);
        eye.height = static_cast<int>(views[i].recommendedImageRectHeight);
        XrSwapchainCreateInfo info{XR_TYPE_SWAPCHAIN_CREATE_INFO};
        info.usageFlags = XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT | XR_SWAPCHAIN_USAGE_SAMPLED_BIT;
        info.format = format;
        info.sampleCount = 1;
        info.width = eye.width;
        info.height = eye.height;
        info.faceCount = 1;
        info.arraySize = 1;
        info.mipCount = 1;
        if (!XR(xrCreateSwapchain(session_, &info, &eye.swapchain))) return false;
        framebuffersFor(eye);
    }
    LOGI("Eye buffers %dx%d, %d× multisampling, %s", eyes_[0].width, eyes_[0].height, samples,
         srgbEyes_ ? "sRGB" : "linear");

    // Handle images, drawn once: the cursor dot, the move bar and the resize bracket.
    cursorSwapchain_ = staticImage(kCursorSize, kCursorSize, Renderer::Cursor);
    barSwapchain_ = staticImage(kBarPixelsWide, kBarPixelsHigh, Renderer::Bar);
    cornerSwapchain_ = staticImage(kCursorSize, kCursorSize, Renderer::Corner);
    if (!cursorSwapchain_ || !barSwapchain_ || !cornerSwapchain_) return false;

    // Menu: an Android surface the Kotlin side draws into with a Canvas.
    XrSwapchainCreateInfo panelInfo{XR_TYPE_SWAPCHAIN_CREATE_INFO};
    panelInfo.usageFlags = XR_SWAPCHAIN_USAGE_SAMPLED_BIT | XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT;
    panelInfo.width = kPanelWidth;
    panelInfo.height = kPanelHeight;
    // Surface swapchains: the producer (Canvas / MediaCodec) picks the format; count fields stay 0.
    jobject surface = nullptr;
    if (!XR(createSurfaceSwapchain_(session_, &panelInfo, &panelSwapchain_, &surface))) return false;
    panelSurface_ = env_->NewGlobalRef(surface);
    env_->CallVoidMethod(activity, onPanelSurface_, panelSurface_, kPanelWidth, kPanelHeight);
    return true;
}

XrSwapchain Theater::staticImage(int width, int height, Renderer::Shape shape) {
    XrSwapchainCreateInfo info{XR_TYPE_SWAPCHAIN_CREATE_INFO};
    info.createFlags = XR_SWAPCHAIN_CREATE_STATIC_IMAGE_BIT;
    info.usageFlags = XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT | XR_SWAPCHAIN_USAGE_SAMPLED_BIT;
    info.format = GL_RGBA8;
    info.sampleCount = 1;
    info.width = width;
    info.height = height;
    info.faceCount = info.arraySize = info.mipCount = 1;
    XrSwapchain swapchain = XR_NULL_HANDLE;
    if (!XR(xrCreateSwapchain(session_, &info, &swapchain))) return XR_NULL_HANDLE;

    uint32_t count = 0;
    xrEnumerateSwapchainImages(swapchain, 0, &count, nullptr);
    std::vector<XrSwapchainImageOpenGLESKHR> images(count, {XR_TYPE_SWAPCHAIN_IMAGE_OPENGL_ES_KHR});
    xrEnumerateSwapchainImages(swapchain, count, &count, reinterpret_cast<XrSwapchainImageBaseHeader*>(images.data()));
    uint32_t index = 0;
    XrSwapchainImageAcquireInfo acquire{XR_TYPE_SWAPCHAIN_IMAGE_ACQUIRE_INFO};
    xrAcquireSwapchainImage(swapchain, &acquire, &index);
    XrSwapchainImageWaitInfo wait{XR_TYPE_SWAPCHAIN_IMAGE_WAIT_INFO};
    wait.timeout = XR_INFINITE_DURATION;
    xrWaitSwapchainImage(swapchain, &wait);

    GLuint framebuffer = 0;
    glGenFramebuffers(1, &framebuffer);
    glBindFramebuffer(GL_FRAMEBUFFER, framebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, images[index].image, 0);
    renderer_.drawShape(shape, width, height);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glDeleteFramebuffers(1, &framebuffer);

    XrSwapchainImageReleaseInfo release{XR_TYPE_SWAPCHAIN_IMAGE_RELEASE_INFO};
    xrReleaseSwapchainImage(swapchain, &release);
    return swapchain;
}

void Theater::initPassthrough() {
    if (!hasPassthrough_ || passthrough_ != XR_NULL_HANDLE) return;
    XrPassthroughCreateInfoFB info{XR_TYPE_PASSTHROUGH_CREATE_INFO_FB};
    if (!XR(createPassthrough_(session_, &info, &passthrough_))) return;
    XrPassthroughLayerCreateInfoFB layerInfo{XR_TYPE_PASSTHROUGH_LAYER_CREATE_INFO_FB};
    layerInfo.passthrough = passthrough_;
    layerInfo.purpose = XR_PASSTHROUGH_LAYER_PURPOSE_RECONSTRUCTION_FB;
    XR(createPassthroughLayer_(session_, &layerInfo, &passthroughLayer_));
}

// ---------------------------------------------------------------------------------------------------------
// Screens

void Theater::addScreen(int kind, int target) {
    // Already showing this window? Bring it in front of the viewer instead of adding a copy.
    for (auto& s : screens_)
        if (s.kind == kind && s.target == target) return;

    Screen s;
    s.id = nextScreenId_++;
    s.kind = kind;
    s.target = target;
    XrSwapchainCreateInfo info{XR_TYPE_SWAPCHAIN_CREATE_INFO};
    info.usageFlags = XR_SWAPCHAIN_USAGE_SAMPLED_BIT | XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT;
    info.width = s.bufferWidth;
    info.height = s.bufferHeight;
    jobject surface = nullptr;
    if (!XR(createSurfaceSwapchain_(session_, &info, &s.swapchain, &surface))) return;
    s.surface = env_->NewGlobalRef(surface);

    placeScreen(s);
    if (theme_ == kThemeCinema && !screen(stageScreenId_)) putOnStage(s);  // the first screen goes up front
    screens_.push_back(s);

    env_->CallVoidMethod(activity, onScreenSurface_, s.id, kind, target, s.surface);
}

void Theater::placeAt(Screen& s, float yaw, float distance) {
    V3 direction = rotate(qaxis({0, 1, 0}, yaw), {0, 0, -1});
    s.center = headPosition_ + direction * distance + V3{0, kScreenLift, 0};
    s.orientation = facing(headPosition_ - s.center);
    s.radius = length(headPosition_ - s.center);
}

/// Puts a new screen in the nearest free spot to straight ahead, beside the others rather than over them.
void Theater::placeScreen(Screen& s) {
    float half = std::atan(s.width / 2 / kScreenDistance) + kScreenGap / 2;
    std::vector<std::pair<float, float>> taken;  // yaw ranges other screens cover
    for (const auto& other : screens_) {
        V3 d = other.center - headPosition_;
        float distance = std::max(std::sqrt(d.x * d.x + d.z * d.z), 0.3f);
        float yaw = yawOf(other.center), otherHalf = std::atan(other.width / 2 / distance) + kScreenGap / 2;
        taken.push_back({yaw - otherHalf, yaw + otherHalf});
    }
    auto free = [&](float yaw) {
        for (auto& range : taken)
            if (yaw + half > range.first && yaw - half < range.second) return false;
        return true;
    };
    float best = 0;
    if (!free(0)) {
        float bestDistance = 1e9f;
        for (auto& range : taken)
            for (float candidate : {range.second + half, range.first - half})
                if (free(candidate) && std::fabs(candidate) < bestDistance) {
                    best = candidate;
                    bestDistance = std::fabs(candidate);
                }
    }
    placeAt(s, heading() + best, kScreenDistance);
}

void Theater::arrangeScreens() {
    // In the cinema, also turn the room to face where you look and put the main screen back up front.
    if (theme_ == kThemeCinema) placeCinema();
    else if (environmentName(theme_)) faceRoom();
    std::vector<Screen*> order;
    for (auto& s : screens_)
        if (theme_ != kThemeCinema || s.id != stageScreenId_) order.push_back(&s);
    if (order.empty()) return placePanel();
    std::sort(order.begin(), order.end(), [&](Screen* a, Screen* b) { return yawOf(a->center) > yawOf(b->center); });
    std::vector<float> halves;
    float total = kScreenGap * static_cast<float>(order.size() - 1);
    for (Screen* s : order) {
        halves.push_back(std::atan(s->width / 2 / kScreenDistance));
        total += 2 * halves.back();
    }
    float yaw = total / 2, base = heading();  // leftmost first (positive yaw is to the left)
    for (size_t i = 0; i < order.size(); i++) {
        yaw -= halves[i];
        placeAt(*order[i], base + yaw, kScreenDistance);
        yaw -= halves[i] + kScreenGap;
    }
    placePanel();
    LOGI("Arranged %zu screens across %.0f°", order.size(), total * 180 / kPi);
}

void Theater::closeScreen(int id) {
    for (size_t i = 0; i < screens_.size(); i++) {
        if (screens_[i].id != id) continue;
        // The decoder must let go of the surface before its swapchain goes away.
        env_->CallVoidMethod(activity, onScreenClosed_, id);
        xrDestroySwapchain(screens_[i].swapchain);
        env_->DeleteGlobalRef(screens_[i].surface);
        screens_.erase(screens_.begin() + static_cast<long>(i));
        for (auto& hand : hands_)
            if (hand.grabbedId == id) hand.grabbedId = -1;
        return;
    }
}

void Theater::setVideoSize(int id, int width, int height) {
    if (Screen* s = screen(id); s && width > 0 && height > 0) {
        bool staged = theme_ == kThemeCinema && id == stageScreenId_ && onStage(*s);
        s->aspect = static_cast<float>(width) / height;
        s->hasVideo = true;
        if (staged) putOnStage(*s);  // refit the big screen to the picture's shape
    }
}

// ---------------------------------------------------------------------------------------------------------
// Surroundings

bool Theater::buildLiveCinema() {
    if (!cinemaBuilt_ && !cinemaFailed_) {
        cinemaBuilt_ = cinema_.init(kFloorY, srgbEyes_);
        cinemaFailed_ = !cinemaBuilt_;
        if (cinemaFailed_) LOGE("The cinema couldn't be built; staying in the dark room");
    }
    return cinemaBuilt_;
}

void Theater::setTheme(int theme) {
    const bool preRendered = environmentName(theme) && hasCube_ && assets_;
    const bool live = theme == kThemeCinema && !preRendered && buildLiveCinema();
    int chosen = preRendered || live ? theme : kThemeDark;

    if (theme_ == kThemeCinema && chosen != kThemeCinema) {
        for (auto& s : screens_) {  // give the cinema's screen back its place in the room
            if (!s.staged) continue;
            s.center = s.homeCenter;
            s.orientation = s.homeOrientation;
            s.width = s.homeWidth;
            s.radius = s.homeRadius;
            s.staged = false;
        }
        stageScreenId_ = -1;
    }
    liveCinema_ = live;
    if (chosen != theme_) {
        theme_ = chosen;
        if (chosen == kThemeCinema) placeCinema();
        else faceRoom();
    }
    if (environmentName(chosen) && !live) environment_.load(assets_, environmentName(chosen));
    else environment_.unload();
    LOGI("Theme %d", theme_);
    notifyModes();
}

/// Stands the cinema around the viewer, its screen where they're looking, and puts the main screen on it.
void Theater::placeCinema() {
    faceRoom();
    Screen* main = screen(stageScreenId_);
    if (!main) {  // the biggest screen showing something (the first, if they're all the same)
        for (auto& s : screens_)
            if (!main || (s.hasVideo && !main->hasVideo) ||
                (s.hasVideo == main->hasVideo && s.width * s.height() > main->width * main->height() + 1e-3f))
                main = &s;
    }
    if (main) putOnStage(*main);
}

void Theater::putOnStage(Screen& s) {
    if (!s.staged) {
        s.homeCenter = s.center;
        s.homeOrientation = s.orientation;
        s.homeWidth = s.width;
        s.homeRadius = s.radius;
        s.staged = true;
    }
    s.width = std::min(Cinema::kScreenWidth, Cinema::kScreenHeight * s.aspect);
    s.center = fromCinema({0, Cinema::kScreenCenterY, Cinema::kScreenZ});
    s.orientation = qaxis({0, 1, 0}, cinemaYaw_);
    s.radius = -Cinema::kScreenZ;  // curved: centred on the viewer's seat
    stageScreenId_ = s.id;
}

bool Theater::onStage(const Screen& s) const {
    V3 offset = toCinema(s.center) - V3{0, Cinema::kScreenCenterY, Cinema::kScreenZ};
    return length(offset) < 0.75f && toCinemaDirection(s.normal()).z > 0.97f;
}

CinemaFrame Theater::cinemaFrame() const {
    CinemaFrame f;
    f.screenCenter = {0, Cinema::kScreenCenterY, Cinema::kScreenZ};
    f.screenRight = {Cinema::kScreenWidth / 2, 0, 0};
    f.screenUp = {0, Cinema::kScreenHeight / 2, 0};
    f.matteHalfWidth = Cinema::kScreenWidth / 2;
    f.matteHalfHeight = Cinema::kScreenHeight / 2;
    const Screen* glow = nullptr;  // the screen on stage, else the biggest one playing
    for (const auto& s : screens_) {
        if (!s.hasVideo) continue;
        if (s.id == stageScreenId_) {
            glow = &s;
            break;
        }
        if (!glow || s.width * s.height() > glow->width * glow->height()) glow = &s;
    }
    if (!glow) return f;
    f.screenCenter = toCinema(glow->center);
    f.screenRight = toCinemaDirection(rotate(glow->orientation, {1, 0, 0})) * (glow->width / 2);
    f.screenUp = toCinemaDirection(rotate(glow->orientation, {0, 1, 0})) * (glow->height() / 2);
    f.screenRadiance = kScreenGlow;
    if (onStage(*glow)) {  // masking closes in around the picture, whatever its shape
        f.matteHalfWidth = std::max(glow->width / 2 - 0.03f, 0.0f);
        f.matteHalfHeight = std::max(glow->height() / 2 - 0.03f, 0.0f);
    }
    return f;
}

void Theater::setRefreshRate(float hz) {
    if (!requestRefreshRate_) return;
    // Ask for exactly the rate pressed. Horizon OS build 210 lists only the rate the display runs at right
    // now (72), so picking from that list always chose 72. If the exact rate is refused, the nearest listed one.
    float asked = hz;
    XrResult result = requestRefreshRate_(session_, hz);
    if (XR_FAILED(result) && !refreshRates_.empty()) {
        asked = refreshRates_[0];
        for (float r : refreshRates_)
            if (std::fabs(r - hz) < std::fabs(asked - hz)) asked = r;
        result = requestRefreshRate_(session_, asked);
    }
    float current = 0;
    if (getRefreshRate_) getRefreshRate_(session_, &current);
    LOGI("Refresh rate: asked for %.0f Hz (result %d), display now reports %.0f Hz", asked, result, current);
    // The switch takes a frame or two; DISPLAY_REFRESH_RATE_CHANGED then reports what the display really runs at.
    refreshRate_ = XR_SUCCEEDED(result) ? asked : current;
    notifyModes();
}

void Theater::setPassthrough(bool on) {
    if (on) initPassthrough();
    if (!passthrough_ || !passthroughLayer_) on = false;
    if (on == passthroughOn_) return notifyModes();
    passthroughOn_ = on;
    if (on) {
        XR(passthroughStart_(passthrough_));
        XR(passthroughLayerResume_(passthroughLayer_));
    } else {
        XR(passthroughLayerPause_(passthroughLayer_));
        XR(passthroughPause_(passthrough_));
    }
    notifyModes();
}

void Theater::placePanel() {
    V3 forward = rotate(headOrientation_, {0, 0, -1});
    forward.y = 0;
    forward = normalize(forward);
    panelCenter_ = headPosition_ + forward * 0.8f + V3{0, -0.46f, 0};
    panelOrientation_ = facing(headPosition_ - panelCenter_);
    panelPlaced_ = true;
}

// ---------------------------------------------------------------------------------------------------------
// Hit testing

Hit Theater::hitScreen(const Screen& s, V3 origin, V3 direction) const {
    Hit hit;
    float t, x, y;
    V3 point, normal;
    if (!curved(s)) {
        V3 n = s.normal();
        float facingDot = dot(direction, n);
        if (facingDot > -1e-4f) return hit;  // pointing away or from behind
        t = dot(s.center - origin, n) / facingDot;
        if (t <= 0) return hit;
        point = origin + direction * t;
        V3 local = rotate(qconj(s.orientation), point - s.center);
        x = local.x;
        y = local.y;
        normal = n;
    } else {
        // The viewer sits at the cylinder's axis, `radius` in front of the screen.
        V3 axisPoint = s.center + s.normal() * s.radius;
        V3 o = rotate(qconj(s.orientation), origin - axisPoint);
        V3 d = rotate(qconj(s.orientation), direction);
        float a = d.x * d.x + d.z * d.z, b = 2 * (o.x * d.x + o.z * d.z);
        float c = o.x * o.x + o.z * o.z - s.radius * s.radius;
        float disc = b * b - 4 * a * c;
        if (a < 1e-6f || disc < 0) return hit;
        t = (-b + std::sqrt(disc)) / (2 * a);
        if (t <= 0) return hit;
        V3 p = o + d * t;
        x = std::atan2(p.x, -p.z) * s.radius;  // arc length from the middle
        y = p.y;
        point = axisPoint + rotate(s.orientation, p);
        normal = rotate(s.orientation, normalize({-p.x, 0, -p.z}));
    }

    float w = s.width, h = s.height();
    float corner = std::min(kCornerZone, 0.25f * std::min(w, h));
    bool nearCorner = std::fabs(x) > w / 2 - corner && std::fabs(y) > h / 2 - corner &&
                      std::fabs(x) < w / 2 + 0.05f && std::fabs(y) < h / 2 + 0.05f;  // the brackets sit just outside
    if (nearCorner) {
        hit.zone = Zone::Corner;
    } else if (std::fabs(x) <= w / 2 && std::fabs(y) <= h / 2) {
        hit.zone = Zone::Body;
    } else if (std::fabs(x) <= kBarWidth / 2 + 0.04f && y < -h / 2 && y > -h / 2 - kBarGap - kBarHeight - 0.04f) {
        hit.zone = Zone::Bar;
    } else {
        return hit;
    }
    hit.hit = true;
    hit.distance = t;
    hit.u = x / w + 0.5f;
    hit.v = 0.5f - y / h;
    hit.point = point;
    hit.normal = normal;
    hit.x = x;
    hit.y = y;
    return hit;
}

Hit Theater::hitPanel(V3 origin, V3 direction) const {
    Hit hit;
    if (!panelPlaced_) return hit;
    V3 n = rotate(panelOrientation_, {0, 0, 1});
    float facingDot = dot(direction, n);
    if (facingDot > -1e-4f) return hit;
    V3 center = panelPosition();
    float t = dot(center - origin, n) / facingDot;
    if (t <= 0) return hit;
    V3 p = origin + direction * t;
    V3 local = rotate(qconj(panelOrientation_), p - center);
    float w = panelWidth(), h = panelHeight();
    if (std::fabs(local.x) > w / 2 || std::fabs(local.y) > h / 2) return hit;
    return {true, t, local.x / w + 0.5f, 0.5f - local.y / h, p, n};
}

// ---------------------------------------------------------------------------------------------------------
// Input

void Theater::haptic(int hand, float amplitude) {
    XrHapticVibration vibration{XR_TYPE_HAPTIC_VIBRATION};
    vibration.duration = 25'000'000;  // 25 ms
    vibration.frequency = XR_FREQUENCY_UNSPECIFIED;
    vibration.amplitude = amplitude;
    XrHapticActionInfo info{XR_TYPE_HAPTIC_ACTION_INFO};
    info.action = hapticAction_;
    info.subactionPath = hands_[hand].path;
    xrApplyHapticFeedback(session_, &info, reinterpret_cast<XrHapticBaseHeader*>(&vibration));
}

void Theater::updateInput(XrTime time, float dt) {
    if (state_ != XR_SESSION_STATE_FOCUSED) {
        for (auto& hand : hands_) hand.tracked = false;
        return;
    }
    XrActiveActionSet active{actionSet_, XR_NULL_PATH};
    XrActionsSyncInfo sync{XR_TYPE_ACTIONS_SYNC_INFO};
    sync.countActiveActionSets = 1;
    sync.activeActionSets = &active;
    xrSyncActions(session_, &sync);

    bool panelPointed = false;
    for (int i = 1; i >= 0; i--) {  // right hand first: it wins the menu when both point at it
        Hand& hand = hands_[i];
        XrSpaceLocation location{XR_TYPE_SPACE_LOCATION};
        xrLocateSpace(hand.aimSpace, local_, time, &location);
        hand.tracked = (location.locationFlags & XR_SPACE_LOCATION_POSITION_VALID_BIT) &&
                       (location.locationFlags & XR_SPACE_LOCATION_ORIENTATION_VALID_BIT);
        if (!hand.tracked) continue;
        hand.origin = fromXr(location.pose.position);
        hand.direction = rotate(location.pose.orientation, {0, 0, -1});
        updateHand(hand, i, dt);

        if (hand.target == Target::Panel && !panelPointed) {
            panelPointed = true;
            panelHovered_ = true;
        }
    }
    if (!panelPointed && panelHovered_) {
        panelHovered_ = false;
        env_->CallVoidMethod(activity, onPanelPointer_, -1.0f, -1.0f, JNI_FALSE);
    }
}

void Theater::updateHand(Hand& hand, int index, float dt) {
    auto button = [&](XrAction action, bool& previous) {
        XrActionStateGetInfo info{XR_TYPE_ACTION_STATE_GET_INFO};
        info.action = action;
        info.subactionPath = hand.path;
        XrActionStateBoolean state{XR_TYPE_ACTION_STATE_BOOLEAN};
        xrGetActionStateBoolean(session_, &info, &state);
        bool now = state.isActive && state.currentState;
        bool pressed = now && !previous;
        previous = now;
        return pressed;
    };
    bool selectPressed = button(selectAction_, hand.select);
    bool grabPressed = button(grabAction_, hand.grab);
    bool closePressed = button(closeAction_, hand.close);
    bool menuPressed = button(menuAction_, hand.menu);

    XrActionStateGetInfo stickInfo{XR_TYPE_ACTION_STATE_GET_INFO};
    stickInfo.action = stickAction_;
    stickInfo.subactionPath = hand.path;
    XrActionStateVector2f stick{XR_TYPE_ACTION_STATE_VECTOR2F};
    xrGetActionStateVector2f(session_, &stickInfo, &stick);
    hand.stick = stick.isActive ? stick.currentState : XrVector2f{0, 0};

    const char* side = index == 0 ? "left" : "right";
    if (selectPressed || grabPressed || closePressed || menuPressed) {
        const char* where = hand.target == Target::Panel ? "menu"
                            : hand.target != Target::Screen ? "nothing"
                            : hand.zone == Zone::Corner    ? "screen corner"
                            : hand.zone == Zone::Bar       ? "screen bar"
                                                           : "screen";
        LOGI("%s hand: %s%s%s%son %s", side, selectPressed ? "trigger " : "", grabPressed ? "grip " : "",
             closePressed ? "B/Y " : "", menuPressed ? "menu " : "", where);
    }
    if (menuPressed) setMenuExpanded(!panelExpanded_);

    // Like Quest windows: trigger or grip, held down, carries what you took hold of.
    bool holding = hand.select || hand.grab;
    bool holdPressed = selectPressed || grabPressed;

    if (hand.grabbedId >= 0) {
        Screen* s = screen(hand.grabbedId);
        const Hand& other = hands_[1 - index];
        bool partnerLetGo = hand.hold == Hold::TwoHand && s && other.grabbedId != s->id;
        if (s && holding && !partnerLetGo) {
            holdScreen(hand, index, *s, dt);
            return;
        }
        release(index);
    }

    // What is the ray pointing at? The nearest of the menu and the screens.
    hand.target = Target::None;
    hand.screenId = -1;
    Hit best = hitPanel(hand.origin, hand.direction);
    if (best.hit) hand.target = Target::Panel;
    for (const auto& s : screens_) {
        if (!s.hasVideo) continue;
        Hit h = hitScreen(s, hand.origin, hand.direction);
        if (h.hit && (!best.hit || h.distance < best.distance)) {
            best = h;
            hand.target = Target::Screen;
            hand.screenId = s.id;
        }
    }
    hand.hitPoint = best.point;
    hand.hitNormal = best.normal;
    hand.hitDistance = best.distance;
    hand.u = best.u;
    hand.v = best.v;
    hand.zone = best.zone;

    if (hand.target == Target::Panel) {
        if (selectPressed) haptic(index, 0.25f);
        env_->CallVoidMethod(activity, onPanelPointer_, hand.u * kPanelWidth, hand.v * kPanelHeight,
                             selectPressed ? JNI_TRUE : JNI_FALSE);
        return;
    }
    Screen* s = hand.target == Target::Screen ? screen(hand.screenId) : nullptr;
    if (!s) return;
    if (closePressed) {
        haptic(index, 0.6f);
        closeScreen(s->id);
        hand.target = Target::None;
        return;
    }
    if (!holdPressed) return;

    const Hand& other = hands_[1 - index];
    if (other.grabbedId == s->id && other.hold != Hold::TwoHand) {
        hand.hold = Hold::TwoHand;  // second hand on it: the spread of the hands sets the size
        hand.startWidth = s->width;
        hand.startReach = length(hand.origin - other.origin);
    } else if (hand.zone == Zone::Corner) {
        hand.hold = Hold::Resize;
        hand.startWidth = s->width;
        hand.startReach = std::max(std::fabs(best.x), std::fabs(best.y) * s->aspect);
    } else {
        hand.hold = Hold::Move;
        hand.grabDistance = hand.hitDistance;
        hand.grabOffset = rotate(qconj(s->orientation), s->center - hand.hitPoint);
    }
    hand.grabbedId = s->id;
    haptic(index, 0.4f);
    LOGI("%s hand took screen %d to %s", side, s->id,
         hand.hold == Hold::Move ? "move it" : hand.hold == Hold::Resize ? "resize it" : "resize it with both hands");
}

void Theater::holdScreen(Hand& hand, int index, Screen& s, float dt) {
    auto deadzone = [](float value) { return std::fabs(value) < 0.2f ? 0.0f : value; };
    switch (hand.hold) {
        case Hold::TwoHand: {
            const Hand& other = hands_[1 - index];
            float ratio = length(hand.origin - other.origin) / std::max(hand.startReach, 0.05f);
            s.width = std::clamp(hand.startWidth * ratio, kMinWidth, kMaxWidth);
            hand.hitPoint = s.center;
            hand.hitNormal = s.normal();
            hand.hitDistance = length(s.center - hand.origin);
            break;
        }
        case Hold::Resize: {
            // Drag a corner: the pointer's distance from the centre sets the size (the centre stays put).
            V3 n = s.normal();
            float facingDot = dot(hand.direction, n);
            if (facingDot < -1e-4f) {
                float t = dot(s.center - hand.origin, n) / facingDot;
                V3 p = hand.origin + hand.direction * t;
                V3 local = rotate(qconj(s.orientation), p - s.center);
                float reach = std::max(std::fabs(local.x), std::fabs(local.y) * s.aspect);
                s.width = std::clamp(hand.startWidth * reach / std::max(hand.startReach, 0.02f), kMinWidth, kMaxWidth);
                hand.hitPoint = p;
                hand.hitNormal = n;
                hand.hitDistance = t;
            }
            break;
        }
        case Hold::Move: {
            // It follows the ray and keeps facing you; the stick pushes/pulls (↕) and resizes (↔).
            hand.grabDistance = std::clamp(hand.grabDistance * (1 + deadzone(hand.stick.y) * dt * 1.5f), 0.4f, 8.0f);
            s.width = std::clamp(s.width * (1 + deadzone(hand.stick.x) * dt * 1.2f), kMinWidth, kMaxWidth);
            V3 grabPoint = hand.origin + hand.direction * hand.grabDistance;
            s.center = grabPoint + rotate(s.orientation, hand.grabOffset);
            s.orientation = facing(headPosition_ - s.center);
            s.radius = std::clamp(length(headPosition_ - s.center), 0.6f, 6.0f);
            hand.hitPoint = grabPoint;
            hand.hitNormal = s.normal();
            hand.hitDistance = hand.grabDistance;
            break;
        }
    }
    hand.target = Target::Screen;
    hand.screenId = s.id;
}

void Theater::release(int index) {
    Hand& hand = hands_[index];
    Hand& other = hands_[1 - index];
    Screen* s = screen(hand.grabbedId);
    if (s) {
        LOGI("%s hand let go of screen %d (%.2f m wide, %.2f m away)", index == 0 ? "left" : "right", s->id, s->width,
             length(s->center - headPosition_));
        // If the other hand was resizing it, that hand carries on carrying it from where it is.
        if (other.grabbedId == s->id && other.hold == Hold::TwoHand) {
            other.hold = Hold::Move;
            other.grabDistance = std::max(dot(s->center - other.origin, other.direction), 0.4f);
            other.grabOffset =
                rotate(qconj(s->orientation), s->center - (other.origin + other.direction * other.grabDistance));
        }
    }
    hand.grabbedId = -1;
    hand.hold = Hold::Move;
}

// ---------------------------------------------------------------------------------------------------------
// Frame

void Theater::pollEvents() {
    XrEventDataBuffer event{XR_TYPE_EVENT_DATA_BUFFER};
    while (xrPollEvent(instance_, &event) == XR_SUCCESS) {
        if (event.type == XR_TYPE_EVENT_DATA_SESSION_STATE_CHANGED) {
            state_ = reinterpret_cast<XrEventDataSessionStateChanged*>(&event)->state;
            LOGI("Session state %d", state_);
            if (state_ == XR_SESSION_STATE_READY) {
                XrSessionBeginInfo begin{XR_TYPE_SESSION_BEGIN_INFO};
                begin.primaryViewConfigurationType = XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO;
                running_ = XR(xrBeginSession(session_, &begin));

                // Highest clocks the headset can hold indefinitely. At POWER_SAVINGS (691 MHz CPU, 285 MHz GPU)
                // the theater missed ~0.4 % of its frames once streams ran at 120 fps. (BOOST is for short bursts
                // and gets throttled, so it would do worse over a film.)
                if (setPerformanceLevel_) {
                    setPerformanceLevel_(session_, XR_PERF_SETTINGS_DOMAIN_CPU_EXT, XR_PERF_SETTINGS_LEVEL_SUSTAINED_HIGH_EXT);
                    setPerformanceLevel_(session_, XR_PERF_SETTINGS_DOMAIN_GPU_EXT, XR_PERF_SETTINGS_LEVEL_SUSTAINED_HIGH_EXT);
                }
            } else if (state_ == XR_SESSION_STATE_STOPPING) {
                xrEndSession(session_);
                running_ = false;
            } else if (state_ == XR_SESSION_STATE_EXITING || state_ == XR_SESSION_STATE_LOSS_PENDING) {
                exitRequested_ = true;
            }
        } else if (event.type == XR_TYPE_EVENT_DATA_INSTANCE_LOSS_PENDING) {
            exitRequested_ = true;
        } else if (event.type == XR_TYPE_EVENT_DATA_DISPLAY_REFRESH_RATE_CHANGED_FB) {
            auto* changed = reinterpret_cast<XrEventDataDisplayRefreshRateChangedFB*>(&event);
            LOGI("Display refresh rate changed: %.0f → %.0f Hz", changed->fromDisplayRefreshRate,
                 changed->toDisplayRefreshRate);
            refreshRate_ = changed->toDisplayRefreshRate;
            notifyModes();
        }
        event = {XR_TYPE_EVENT_DATA_BUFFER};
    }
}

void Theater::frame() {
    XrFrameWaitInfo waitInfo{XR_TYPE_FRAME_WAIT_INFO};
    XrFrameState frameState{XR_TYPE_FRAME_STATE};
    if (!XR(xrWaitFrame(session_, &waitInfo, &frameState))) return;
    XrFrameBeginInfo beginInfo{XR_TYPE_FRAME_BEGIN_INFO};
    xrBeginFrame(session_, &beginInfo);

    XrTime time = frameState.predictedDisplayTime;
    if (hasRefreshRate_ && refreshRates_.empty() && time >= nextRefreshQuery_) {
        nextRefreshQuery_ = time + 2'000'000'000;
        uint32_t count = 0;
        XrResult result = enumerateRefreshRates_(session_, 0, &count, nullptr);
        refreshRates_.resize(count);
        if (count > 0) result = enumerateRefreshRates_(session_, count, &count, refreshRates_.data());
        std::string rates;
        for (float r : refreshRates_) rates += std::to_string(static_cast<int>(r)) + " ";
        LOGI("Refresh rates offered: %s(result %d)", rates.c_str(), result);
        // Some Horizon OS builds list none; the Quest 3 panel runs at these. (An app whose manifest doesn't list the
        // headset in com.oculus.supportedDevices is offered only 72.)
        if (refreshRates_.empty()) refreshRates_ = {72, 80, 90, 120};
        // 120 Hz: a 60 fps stream then gets exactly two refreshes per frame, so scrolling doesn't judder.
        if (!refreshRates_.empty()) setRefreshRate(120);
    }
    float dt = lastTime_ ? std::clamp((time - lastTime_) / 1e9f, 0.0f, 0.1f) : 0.0f;
    lastTime_ = time;

    XrSpaceLocation headLocation{XR_TYPE_SPACE_LOCATION};
    xrLocateSpace(head_, local_, time, &headLocation);
    if (headLocation.locationFlags & XR_SPACE_LOCATION_POSITION_VALID_BIT) {
        headPosition_ = fromXr(headLocation.pose.position);
        headOrientation_ = headLocation.pose.orientation;
        if (!panelPlaced_) placePanel();
    }
    // A pre-rendered room is a photo at infinity: it moves with your head. So the cinema's screen has to as
    // well, or the picture slides off it when you lean or sit down somewhere else. (Moved off the stage by
    // hand, a screen stays put like any other.)
    if (theme_ == kThemeCinema && !liveCinema_) {
        V3 moved = headPosition_ - cinemaOrigin_;
        if (Screen* stage = screen(stageScreenId_); stage && onStage(*stage)) stage->center = stage->center + moved;
        cinemaOrigin_ = headPosition_;
    }

    {
        std::vector<std::function<void()>> commands;
        {
            std::lock_guard<std::mutex> lock(commandsMutex_);
            commands.swap(commands_);
        }
        for (auto& command : commands) command();
    }
    updateInput(time, dt);

    std::vector<XrCompositionLayerBaseHeader*> layers;
    XrCompositionLayerPassthroughFB passthroughLayer{XR_TYPE_COMPOSITION_LAYER_PASSTHROUGH_FB};
    XrCompositionLayerProjection projectionLayer{XR_TYPE_COMPOSITION_LAYER_PROJECTION};
    XrCompositionLayerProjectionView projectionViews[2]{};
    std::vector<XrCompositionLayerQuad> quads;
    std::vector<XrCompositionLayerCylinderKHR> cylinders;
    quads.reserve(screens_.size() + 8);
    cylinders.reserve(screens_.size());
    XrCompositionLayerSettingsFB sharpText{XR_TYPE_COMPOSITION_LAYER_SETTINGS_FB};
    // Screens usually carry more pixels than they cover in the view (a Retina desktop is 3200+ wide), so the
    // compositor's high-quality downsampling keeps small text crisp instead of shimmering.
    sharpText.layerFlags = XR_COMPOSITION_LAYER_SETTINGS_QUALITY_SUPER_SAMPLING_BIT_FB |
                           (sharpen_ ? XR_COMPOSITION_LAYER_SETTINGS_QUALITY_SHARPENING_BIT_FB : 0);
    // Android surfaces start at the top row; OpenXR images at the bottom. Without this, screens and the menu
    // show upside-down (and clicks land on the mirrored spot).
    XrCompositionLayerImageLayoutFB topDown{XR_TYPE_COMPOSITION_LAYER_IMAGE_LAYOUT_FB};
    topDown.flags = XR_COMPOSITION_LAYER_IMAGE_LAYOUT_VERTICAL_FLIP_BIT_FB;
    void* surfaceLayout = hasImageLayout_ ? &topDown : nullptr;
    if (hasLayerSettings_) {
        sharpText.next = surfaceLayout;
    }
    void* screenSettings = hasLayerSettings_ ? static_cast<void*>(&sharpText) : surfaceLayout;
    XrCompositionLayerColorScaleBiasKHR compensation{XR_TYPE_COMPOSITION_LAYER_COLOR_SCALE_BIAS_KHR};
    compensation.colorScale = {gain_, gain_, gain_, 1};
    compensation.colorBias = {lift_, lift_, lift_, 0};
    compensation.next = screenSettings;
    if (hasColorScaleBias_ && (lift_ != 0 || gain_ != 1)) screenSettings = &compensation;
    XrCompositionLayerColorScaleBiasKHR menuCompensation = compensation;
    XrCompositionLayerColorScaleBiasKHR roomCompensation = compensation;
    roomCompensation.next = nullptr;
    bool surroundings = false;  // a pre-rendered room, decoded and uploaded
    if (environmentName(theme_) && !liveCinema_) {
        surroundings = environment_.update(session_) && !passthroughOn_;
        if (environment_.failed()) {
            // The cinema can still be drawn live; any other room falls back to the dark room.
            if (theme_ == kThemeCinema && buildLiveCinema()) {
                environment_.unload();
                liveCinema_ = true;
                notifyModes();
            } else {
                setTheme(kThemeDark);
            }
        }
    }
    const bool cinema = theme_ == kThemeCinema && liveCinema_ && !passthroughOn_;
    // The pre-rendered cinema lit by its big screen: while a picture plays there, fading in and out.
    float screenLightTarget = 0;
    if (surroundings && theme_ == kThemeCinema && environment_.screenLight(0) && hasColorScaleBias_) {
        const Screen* stage = screen(stageScreenId_);
        if (stage && stage->hasVideo && onStage(*stage)) screenLightTarget = kScreenGlow;
    }
    if ((screenLightTarget > 0) != screenLightOn_) {
        screenLightOn_ = screenLightTarget > 0;
        LOGI("The big screen's light %s", screenLightOn_ ? "fades in" : "fades out");
    }
    screenLight_ += (screenLightTarget - screenLight_) * std::min(1.0f, dt / 0.35f);
    XrCompositionLayerColorScaleBiasKHR surroundingsCompensation = roomCompensation;
    XrCompositionLayerCubeKHR cubes[2]{}, screenLightCubes[2]{};
    XrCompositionLayerColorScaleBiasKHR screenLightScale{XR_TYPE_COMPOSITION_LAYER_COLOR_SCALE_BIAS_KHR};
    const bool transparentRoom = passthroughOn_ || surroundings;

    if (frameState.shouldRender) {
        if (passthroughOn_) {
            passthroughLayer.flags = XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT;
            passthroughLayer.layerHandle = passthroughLayer_;
            layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&passthroughLayer));
        }

        if (surroundings) {  // the pre-rendered room, a cube map per eye, behind everything
            for (int i = 0; i < 2; i++) {
                cubes[i] = {XR_TYPE_COMPOSITION_LAYER_CUBE_KHR};
                if (hasColorScaleBias_ && (lift_ != 0 || gain_ != 1)) cubes[i].next = &surroundingsCompensation;
                cubes[i].space = local_;
                cubes[i].eyeVisibility = i == 0 ? XR_EYE_VISIBILITY_LEFT : XR_EYE_VISIBILITY_RIGHT;
                cubes[i].swapchain = environment_.swapchain(i);
                cubes[i].imageArrayIndex = 0;
                cubes[i].orientation = qaxis({0, 1, 0}, cinemaYaw_);
                layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&cubes[i]));
            }
            // The light the picture throws into the cinema, added over the room: the layer's colour is scaled to
            // the picture's brightness and its alpha to 0, so with premultiplied alpha the compositor adds it
            // instead of covering what's behind (and it needs no lift: the room layer already has that).
            if (screenLight_ > 0.002f && environment_.screenLight(0)) {
                float level = screenLight_ * gain_;
                screenLightScale.colorScale = {level * kScreenTint[0], level * kScreenTint[1],
                                               level * kScreenTint[2], 0};
                screenLightScale.colorBias = {0, 0, 0, 0};
                for (int i = 0; i < 2; i++) {
                    screenLightCubes[i] = cubes[i];
                    screenLightCubes[i].next = &screenLightScale;
                    screenLightCubes[i].layerFlags = XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT;
                    screenLightCubes[i].swapchain = environment_.screenLight(i);
                    layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&screenLightCubes[i]));
                }
            }
        }

        // Surroundings drawn live (the floor grid, or the cinema) and controller rays.
        CinemaFrame room;
        M4 roomModel{};
        if (cinema) {
            room = cinemaFrame();
            roomModel = cinemaModel();
        }
        XrViewLocateInfo locateInfo{XR_TYPE_VIEW_LOCATE_INFO};
        locateInfo.viewConfigurationType = XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO;
        locateInfo.displayTime = time;
        locateInfo.space = local_;
        XrViewState viewState{XR_TYPE_VIEW_STATE};
        XrView views[2] = {{XR_TYPE_VIEW}, {XR_TYPE_VIEW}};
        uint32_t viewCount = 0;
        xrLocateViews(session_, &locateInfo, &viewState, 2, &viewCount, views);
        for (int i = 0; i < 2; i++) {
            Eye& eye = eyes_[i];
            uint32_t index = 0;
            XrSwapchainImageAcquireInfo acquire{XR_TYPE_SWAPCHAIN_IMAGE_ACQUIRE_INFO};
            xrAcquireSwapchainImage(eye.swapchain, &acquire, &index);
            XrSwapchainImageWaitInfo wait{XR_TYPE_SWAPCHAIN_IMAGE_WAIT_INFO};
            wait.timeout = XR_INFINITE_DURATION;
            xrWaitSwapchainImage(eye.swapchain, &wait);

            M4 viewProjection = mul(projection(views[i].fov, 0.05f, 100.0f), invertRigid(fromPose(views[i].pose)));
            V3 eyePosition = fromXr(views[i].pose.position);
            renderer_.beginEye(eye.framebuffers[index], eye.width, eye.height, transparentRoom);
            if (cinema) {
                room.eye = toCinema(eyePosition);
                cinema_.draw(viewProjection, roomModel, room);
            } else if (!transparentRoom) {
                renderer_.drawFloor(viewProjection, eyePosition, kFloorY);
            }
            for (const auto& hand : hands_) {
                if (!hand.tracked) continue;
                V3 end = hand.target != Target::None ? hand.hitPoint : hand.origin + hand.direction * 2.5f;
                V3 color = hand.grabbedId >= 0 ? V3{0.45f, 0.7f, 1.0f} : V3{1, 1, 1};
                renderer_.drawRay(viewProjection, eyePosition, hand.origin, end, color);
            }
            renderer_.endEye();
            XrSwapchainImageReleaseInfo release{XR_TYPE_SWAPCHAIN_IMAGE_RELEASE_INFO};
            xrReleaseSwapchainImage(eye.swapchain, &release);

            projectionViews[i] = {XR_TYPE_COMPOSITION_LAYER_PROJECTION_VIEW};
            projectionViews[i].pose = views[i].pose;
            projectionViews[i].fov = views[i].fov;
            projectionViews[i].subImage.swapchain = eye.swapchain;
            projectionViews[i].subImage.imageRect = {{0, 0}, {eye.width, eye.height}};
        }
        projectionLayer.space = local_;
        projectionLayer.viewCount = 2;
        projectionLayer.views = projectionViews;
        if (transparentRoom) projectionLayer.layerFlags = XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT;
        // The cinema is mostly shades the headset would crush to black: it gets the same lift as the screens.
        if (cinema && hasColorScaleBias_ && (lift_ != 0 || gain_ != 1)) projectionLayer.next = &roomCompensation;
        layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&projectionLayer));

        // Screens, straight from the decoders. The compositor takes a limited number of layers; keep room
        // for the menu and two cursors.
        const size_t reserved = 3;
        for (const auto& s : screens_) {
            if (!s.hasVideo) continue;
            if (layers.size() + 1 + reserved > maxLayers_) break;
            XrSwapchainSubImage image{s.swapchain, {{0, 0}, {s.bufferWidth, s.bufferHeight}}, 0};
            if (curved(s) && hasCylinder_) {
                XrCompositionLayerCylinderKHR layer{XR_TYPE_COMPOSITION_LAYER_CYLINDER_KHR};
                layer.next = screenSettings;
                layer.space = local_;
                layer.eyeVisibility = XR_EYE_VISIBILITY_BOTH;
                layer.subImage = image;
                layer.pose = pose(s.center + s.normal() * s.radius, s.orientation);
                layer.radius = s.radius;
                layer.centralAngle = std::min(s.width / s.radius, 1.9f * kPi);
                layer.aspectRatio = s.aspect;
                cylinders.push_back(layer);
                layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&cylinders.back()));
            } else {
                XrCompositionLayerQuad layer{XR_TYPE_COMPOSITION_LAYER_QUAD};
                layer.next = screenSettings;
                layer.space = local_;
                layer.eyeVisibility = XR_EYE_VISIBILITY_BOTH;
                layer.subImage = image;
                layer.pose = pose(s.center, s.orientation);
                layer.size = {s.width, s.height()};
                quads.push_back(layer);
                layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&quads.back()));
            }
        }

        // The screen you're pointing at (or holding) shows its handles: a bar underneath to move it and
        // brackets at the corners to resize it, like Quest windows.
        int focusId = -1;
        for (int i = 1; i >= 0 && focusId < 0; i--) {
            const Hand& hand = hands_[i];
            if (!hand.tracked) continue;
            if (hand.grabbedId >= 0) focusId = hand.grabbedId;
            else if (hand.target == Target::Screen) focusId = hand.screenId;
        }
        const Screen* focus = screen(focusId);
        if (focus && focus->hasVideo && layers.size() + 5 + reserved <= maxLayers_) {
            auto handle = [&](XrSwapchain image, int pixelsWide, int pixelsHigh, XrPosef where, XrExtent2Df size) {
                XrCompositionLayerQuad layer{XR_TYPE_COMPOSITION_LAYER_QUAD};
                layer.layerFlags = XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT;
                layer.space = local_;
                layer.eyeVisibility = XR_EYE_VISIBILITY_BOTH;
                layer.subImage = {image, {{0, 0}, {pixelsWide, pixelsHigh}}, 0};
                layer.pose = where;
                layer.size = size;
                quads.push_back(layer);
                layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&quads.back()));
            };
            float w = focus->width, h = focus->height();
            handle(barSwapchain_, kBarPixelsWide, kBarPixelsHigh,
                   pose(screenPoint(*focus, 0, -h / 2 - kBarGap), focus->orientation), {kBarWidth, kBarHeight});
            // The bracket image is a bottom-right corner; turn it for the others.
            const struct { float sx, sy, turn; } corners[] = {
                {1, -1, 0}, {1, 1, kPi / 2}, {-1, 1, kPi}, {-1, -1, -kPi / 2}};
            for (const auto& c : corners) {
                float x = c.sx * (w / 2 + 0.012f), y = c.sy * (h / 2 + 0.012f);
                Quat orientation = qmul(screenOrientation(*focus, x), qaxis({0, 0, 1}, c.turn));
                handle(cornerSwapchain_, kCursorSize, kCursorSize, pose(screenPoint(*focus, x, y), orientation),
                       {kHandleSize, kHandleSize});
            }
        }

        if (panelPlaced_) {
            XrCompositionLayerQuad layer{XR_TYPE_COMPOSITION_LAYER_QUAD};
            menuCompensation.next = surfaceLayout;
            layer.next = hasColorScaleBias_ && (lift_ != 0 || gain_ != 1) ? &menuCompensation : surfaceLayout;
            layer.layerFlags = XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT;
            layer.space = local_;
            layer.eyeVisibility = XR_EYE_VISIBILITY_BOTH;
            layer.subImage = {panelSwapchain_, {{0, 0}, {kPanelWidth, kPanelHeight}}, 0};
            layer.pose = pose(panelPosition(), panelOrientation_);
            layer.size = {panelWidth(), panelHeight()};
            quads.push_back(layer);
            layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&quads.back()));
        }

        // Cursors on top of everything, a constant size in view.
        for (const auto& hand : hands_) {
            if (!hand.tracked || hand.target == Target::None) continue;
            XrCompositionLayerQuad layer{XR_TYPE_COMPOSITION_LAYER_QUAD};
            layer.layerFlags = XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT;
            layer.space = local_;
            layer.eyeVisibility = XR_EYE_VISIBILITY_BOTH;
            layer.subImage = {cursorSwapchain_, {{0, 0}, {kCursorSize, kCursorSize}}, 0};
            layer.pose = pose(hand.hitPoint + hand.hitNormal * 0.004f, facing(hand.hitNormal));
            float size = std::max(0.012f * hand.hitDistance, 0.006f);
            layer.size = {size, size};
            quads.push_back(layer);
            layers.push_back(reinterpret_cast<XrCompositionLayerBaseHeader*>(&quads.back()));
        }
    }

    XrFrameEndInfo endInfo{XR_TYPE_FRAME_END_INFO};
    endInfo.displayTime = time;
    endInfo.environmentBlendMode = XR_ENVIRONMENT_BLEND_MODE_OPAQUE;
    endInfo.layerCount = static_cast<uint32_t>(layers.size());
    endInfo.layers = layers.data();
    XrResult ended = xrEndFrame(session_, &endInfo);
    static bool reported = false;
    if (XR_FAILED(ended) && !reported) {
        reported = true;
        LOGE("xrEndFrame failed: %d (%zu layers)", ended, layers.size());
    }
}

// ---------------------------------------------------------------------------------------------------------
// Lifetime

void Theater::run() {
    vm->AttachCurrentThread(&env_, nullptr);
    jclass cls = env_->GetObjectClass(activity);
    onScreenSurface_ = env_->GetMethodID(cls, "onScreenSurface", "(IIILandroid/view/Surface;)V");
    onScreenClosed_ = env_->GetMethodID(cls, "onScreenClosed", "(I)V");
    onPanelSurface_ = env_->GetMethodID(cls, "onPanelSurface", "(Landroid/view/Surface;II)V");
    onPanelPointer_ = env_->GetMethodID(cls, "onPanelPointer", "(FFZ)V");
    onModes_ = env_->GetMethodID(cls, "onModes", "(ZZZFZZI)V");
    onXrExit_ = env_->GetMethodID(cls, "onXrExit", "()V");
    jmethodID getAssets = env_->GetMethodID(cls, "getAssets", "()Landroid/content/res/AssetManager;");
    assetManager_ = env_->NewGlobalRef(env_->CallObjectMethod(activity, getAssets));
    assets_ = AAssetManager_fromJava(env_, assetManager_);

    if (initEgl() && initXr() && initSession()) {
        char value[PROP_VALUE_MAX] = {};  // re-tune the compensation for another headset without rebuilding
        if (__system_property_get("debug.questdisplay.lift", value) > 0) lift_ = std::strtof(value, nullptr);
        if (__system_property_get("debug.questdisplay.gain", value) > 0) gain_ = std::strtof(value, nullptr);
        LOGI("Picture compensation: gain %.3f, lift %.3f (colour scale/bias %d)", gain_, lift_, hasColorScaleBias_);
        setVivid(vivid_);
        LOGI("Theater ready (cylinder %d, passthrough %d, layer settings %d, image layout %d, hands %d)", hasCylinder_,
             hasPassthrough_, hasLayerSettings_, hasImageLayout_, hasHandInteraction_);
        notifyModes();
        while (!quit && !exitRequested_) {
            pollEvents();
            if (!running_) {
                usleep(10'000);
                continue;
            }
            frame();
        }
    } else {
        LOGE("Couldn't start the theater");
        exitRequested_ = true;
    }
    teardown();
    if (!quit) env_->CallVoidMethod(activity, onXrExit_);
    vm->DetachCurrentThread();
}

void Theater::teardown() {
    while (!screens_.empty()) closeScreen(screens_.back().id);
    environment_.stop();  // before the assets go: it may be decoding from them
    if (assetManager_) env_->DeleteGlobalRef(assetManager_);
    if (panelSwapchain_) xrDestroySwapchain(panelSwapchain_);
    if (panelSurface_) env_->DeleteGlobalRef(panelSurface_);
    for (XrSwapchain image : {cursorSwapchain_, barSwapchain_, cornerSwapchain_})
        if (image) xrDestroySwapchain(image);
    for (auto& eye : eyes_)
        if (eye.swapchain) xrDestroySwapchain(eye.swapchain);
    if (session_) xrDestroySession(session_);
    if (instance_) xrDestroyInstance(instance_);
    if (display_ != EGL_NO_DISPLAY) {
        eglMakeCurrent(display_, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        if (pbuffer_ != EGL_NO_SURFACE) eglDestroySurface(display_, pbuffer_);
        if (context_ != EGL_NO_CONTEXT) eglDestroyContext(display_, context_);
        eglTerminate(display_);
    }
}

Theater* from(jlong handle) { return reinterpret_cast<Theater*>(handle); }

}  // namespace

// ---------------------------------------------------------------------------------------------------------
// JNI: dev.questdisplay.receiver.TheaterActivity

extern "C" {

JNIEXPORT jlong JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeCreate(JNIEnv* env, jobject self) {
    auto* theater = new Theater();
    env->GetJavaVM(&theater->vm);
    theater->activity = env->NewGlobalRef(self);
    theater->thread = std::thread([theater] { theater->run(); });
    return reinterpret_cast<jlong>(theater);
}

JNIEXPORT void JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeDestroy(JNIEnv* env, jobject, jlong handle) {
    Theater* theater = from(handle);
    theater->quit = true;
    if (theater->thread.joinable()) theater->thread.join();
    env->DeleteGlobalRef(theater->activity);
    delete theater;
}

JNIEXPORT void JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeAddScreen(JNIEnv*, jobject, jlong handle,
                                                                                    jint kind, jint target) {
    Theater* theater = from(handle);
    theater->post([theater, kind, target] { theater->addScreen(kind, target); });
}

JNIEXPORT void JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeCloseScreen(JNIEnv*, jobject, jlong handle,
                                                                                      jint id) {
    Theater* theater = from(handle);
    theater->post([theater, id] { theater->closeScreen(id); });
}

JNIEXPORT void JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeSetVideoSize(JNIEnv*, jobject, jlong handle,
                                                                                       jint id, jint width, jint height) {
    Theater* theater = from(handle);
    theater->post([theater, id, width, height] { theater->setVideoSize(id, width, height); });
}

JNIEXPORT void JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeSetPassthrough(JNIEnv*, jobject,
                                                                                         jlong handle, jboolean on) {
    Theater* theater = from(handle);
    theater->post([theater, on] { theater->setPassthrough(on); });
}

JNIEXPORT void JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeSetCurved(JNIEnv*, jobject, jlong handle,
                                                                                    jboolean on) {
    Theater* theater = from(handle);
    theater->post([theater, on] { theater->setCurved(on); });
}

JNIEXPORT void JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeSetRefreshRate(JNIEnv*, jobject, jlong handle,
                                                                                          jfloat hz) {
    Theater* theater = from(handle);
    theater->post([theater, hz] { theater->setRefreshRate(hz); });
}

JNIEXPORT void JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeSetVivid(JNIEnv*, jobject, jlong handle,
                                                                                   jboolean on) {
    Theater* theater = from(handle);
    theater->post([theater, on] { theater->setVivid(on); });
}

JNIEXPORT void JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeSetSharpen(JNIEnv*, jobject, jlong handle,
                                                                                     jboolean on) {
    Theater* theater = from(handle);
    theater->post([theater, on] { theater->setSharpen(on); });
}

JNIEXPORT void JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeSetTheme(JNIEnv*, jobject, jlong handle,
                                                                                   jint theme) {
    Theater* theater = from(handle);
    theater->post([theater, theme] { theater->setTheme(theme); });
}

JNIEXPORT void JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeArrange(JNIEnv*, jobject, jlong handle) {
    Theater* theater = from(handle);
    theater->post([theater] { theater->arrangeScreens(); });
}

JNIEXPORT void JNICALL Java_dev_questdisplay_receiver_TheaterActivity_nativeSetMenuVisible(JNIEnv*, jobject,
                                                                                         jlong handle, jboolean visible) {
    Theater* theater = from(handle);
    theater->post([theater, visible] { theater->setMenuExpanded(visible); });
}

}  // extern "C"
