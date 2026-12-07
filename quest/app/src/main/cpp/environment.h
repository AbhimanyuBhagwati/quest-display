// Pre-rendered surroundings: a stereo pair of cube maps (one per eye), path-traced on the Mac by
// quest/environments and shipped in the APK. The compositor shows them as cube layers behind everything, so a
// photo-real room costs the GPU nothing per frame beyond sampling it.
//
// A room may come with a second pair, the light a white screen throws into it (the Cinema's), which the theater
// adds over the first while a picture plays.
#pragma once

#include <android/asset_manager.h>

#define XR_USE_PLATFORM_ANDROID
#define XR_USE_GRAPHICS_API_OPENGL_ES
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <jni.h>
#include <openxr/openxr.h>
#include <openxr/openxr_platform.h>

#include <condition_variable>
#include <cstdint>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

class Environment {
public:
    Environment();
    ~Environment();

    /// Asks for assets/environments/<name>/{left,right}.jpg (and screen_{left,right}.jpg if the room has them),
    /// decoded on a thread of its own. Never blocks: a room still decoding when another is asked for is thrown
    /// away once its decode finishes.
    void load(AAssetManager* assets, const std::string& name);
    /// Call every frame on the XR thread: once decoded, uploads a face per frame into static cube swapchains.
    /// Returns true when the room is ready to show.
    bool update(XrSession session);
    /// Frees the room (switching to a theme that doesn't need one).
    void unload();
    /// Frees the room and ends the decoding thread, waiting for any decode in progress (it reads the assets).
    void stop();

    bool failed() const { return state_ == Failed; }
    /// The room, for one eye.
    XrSwapchain swapchain(int eye) const { return images_[eye].swapchain; }
    /// The light a white screen throws into the room, for one eye; null if the room has none.
    XrSwapchain screenLight(int eye) const { return count_ == 4 ? images_[2 + eye].swapchain : XR_NULL_HANDLE; }

private:
    enum State { Empty, Decoding, Uploading, Ready, Failed };
    static constexpr int kMaxImages = 4;  // left, right, then the screen light's left and right
    struct Image {
        std::vector<uint8_t> pixels;  // the atlas: 3 × 2 faces, RGBA
        int width = 0, height = 0;
        XrSwapchain swapchain = XR_NULL_HANDLE;
        GLuint texture = 0;
    };

    void decodeLoop();
    void destroySwapchains();

    // XR thread only.
    std::string name_;
    State state_ = Empty;
    Image images_[kMaxImages];
    int count_ = 0;  // 2, or 4 with the screen light
    int face_ = 0, uploaded_ = 0;

    // Shared with the decoding thread, under mutex_.
    std::mutex mutex_;
    std::condition_variable wake_;
    int request_ = 0;              // bumped by every load() and unload(); a decode is kept only if it's still current
    std::string requestName_;      // the room asked for, empty for none
    AAssetManager* assets_ = nullptr;
    int decodedRequest_ = 0;       // the request the pixels below are for (0: nothing waiting)
    bool decodedOk_ = false;
    int decodedCount_ = 0;
    Image decoded_[kMaxImages];
    bool quit_ = false;
    std::thread worker_;
};
