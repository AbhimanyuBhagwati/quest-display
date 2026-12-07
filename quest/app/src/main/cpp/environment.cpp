#include "environment.h"

#include <android/imagedecoder.h>
#include <android/log.h>

#include <chrono>

#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, "QuestTheater", __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "QuestTheater", __VA_ARGS__)

namespace {

bool decode(AAssetManager* assets, const std::string& path, std::vector<uint8_t>& pixels, int& width, int& height) {
    AAsset* asset = AAssetManager_open(assets, path.c_str(), AASSET_MODE_STREAMING);
    if (!asset) {
        LOGE("No surroundings image %s in the app", path.c_str());
        return false;
    }
    AImageDecoder* decoder = nullptr;
    bool ok = AImageDecoder_createFromAAsset(asset, &decoder) == ANDROID_IMAGE_DECODER_SUCCESS &&
              AImageDecoder_setAndroidBitmapFormat(decoder, ANDROID_BITMAP_FORMAT_RGBA_8888) ==
                  ANDROID_IMAGE_DECODER_SUCCESS;
    if (ok) {
        const AImageDecoderHeaderInfo* info = AImageDecoder_getHeaderInfo(decoder);
        width = AImageDecoderHeaderInfo_getWidth(info);
        height = AImageDecoderHeaderInfo_getHeight(info);
        size_t stride = static_cast<size_t>(width) * 4;
        pixels.resize(stride * static_cast<size_t>(height));
        ok = AImageDecoder_decodeImage(decoder, pixels.data(), stride, pixels.size()) == ANDROID_IMAGE_DECODER_SUCCESS;
        if (!ok) LOGE("Couldn't decode %s", path.c_str());
    }
    if (decoder) AImageDecoder_delete(decoder);
    AAsset_close(asset);
    return ok;
}

bool has(AAssetManager* assets, const std::string& path) {
    AAsset* asset = AAssetManager_open(assets, path.c_str(), AASSET_MODE_UNKNOWN);
    if (asset) AAsset_close(asset);
    return asset != nullptr;
}

// Gives back a decoded image's memory on a thread of its own: freeing 150 MB takes over a second on a Quest 3
// (measured 1.2 s), which on the render thread would freeze the picture.
void discard(std::vector<uint8_t>& pixels) {
    if (pixels.capacity() == 0) return;
    std::thread([doomed = std::move(pixels)]() mutable { std::vector<uint8_t>().swap(doomed); }).detach();
    pixels = {};
}

}  // namespace

Environment::Environment() : worker_([this] { decodeLoop(); }) {}

Environment::~Environment() { stop(); }

void Environment::stop() {
    unload();
    {
        std::lock_guard<std::mutex> lock(mutex_);
        quit_ = true;
    }
    wake_.notify_one();
    if (worker_.joinable()) worker_.join();  // waits at most for the decode in progress
}

void Environment::destroySwapchains() {
    for (Image& image : images_) {
        if (image.swapchain) xrDestroySwapchain(image.swapchain);
        image.swapchain = XR_NULL_HANDLE;
        image.texture = 0;
    }
}

void Environment::decodeLoop() {
    int handled = 0;
    for (;;) {
        int request;
        std::string name;
        AAssetManager* assets;
        {
            std::unique_lock<std::mutex> lock(mutex_);
            wake_.wait(lock, [&] { return quit_ || request_ != handled; });
            if (quit_) return;
            request = handled = request_;
            name = requestName_;
            assets = assets_;
        }
        if (name.empty() || !assets) continue;

        auto start = std::chrono::steady_clock::now();
        const std::string folder = "environments/" + name + "/";
        const char* files[kMaxImages] = {"left.jpg", "right.jpg", "screen_left.jpg", "screen_right.jpg"};
        int count = has(assets, folder + files[2]) ? 4 : 2;
        Image images[kMaxImages];
        bool ok[kMaxImages] = {};
        auto decodeImage = [&](int i) {
            ok[i] = decode(assets, folder + files[i], images[i].pixels, images[i].width, images[i].height);
        };
        // All at once, a core each (a JPEG decodes on one thread).
        std::vector<std::thread> others;
        for (int i = 1; i < count; i++) others.emplace_back(decodeImage, i);
        decodeImage(0);
        for (auto& t : others) t.join();
        bool good = true;
        for (int i = 0; i < count; i++)
            good = good && ok[i] && images[i].width == images[0].width && images[i].height == images[0].height;
        good = good && images[0].width * 2 == images[0].height * 3;
        auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start);

        std::lock_guard<std::mutex> lock(mutex_);
        if (request != request_) {  // another room (or none) was asked for meanwhile
            for (Image& image : images) discard(image.pixels);
            continue;
        }
        if (good) LOGI("Surroundings %s decoded (%dx%d per eye%s) in %lld ms", name.c_str(), images[0].width,
                       images[0].height, count == 4 ? ", with the screen's light" : "",
                       static_cast<long long>(ms.count()));
        else LOGE("Surroundings %s: images missing or not 3 x 2 cube faces", name.c_str());
        for (int i = 0; i < kMaxImages; i++) {
            discard(decoded_[i].pixels);
            decoded_[i] = std::move(images[i]);
        }
        decodedRequest_ = request;
        decodedOk_ = good;
        decodedCount_ = count;
    }
}

void Environment::load(AAssetManager* assets, const std::string& name) {
    if (name == name_ && state_ != Failed && state_ != Empty) return;
    unload();
    name_ = name;
    state_ = Decoding;
    {
        std::lock_guard<std::mutex> lock(mutex_);
        request_++;
        requestName_ = name;
        assets_ = assets;
    }
    wake_.notify_one();
}

void Environment::unload() {
    destroySwapchains();
    for (Image& image : images_) {
        discard(image.pixels);
        image.width = image.height = 0;
    }
    name_.clear();
    count_ = uploaded_ = 0;
    state_ = Empty;
    std::lock_guard<std::mutex> lock(mutex_);
    request_++;
    requestName_.clear();
    for (Image& image : decoded_) discard(image.pixels);
    decodedRequest_ = 0;
}

bool Environment::update(XrSession session) {
    if (state_ == Ready) return true;
    if (state_ == Decoding) {
        bool ok;
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (decodedRequest_ != request_) return false;  // still decoding
            for (int i = 0; i < kMaxImages; i++) {
                images_[i].pixels = std::move(decoded_[i].pixels);
                images_[i].width = decoded_[i].width;
                images_[i].height = decoded_[i].height;
            }
            decodedRequest_ = 0;
            ok = decodedOk_;
            count_ = decodedCount_;
        }
        if (!ok) {
            for (Image& image : images_) discard(image.pixels);
            state_ = Failed;
            return false;
        }
        face_ = images_[0].width / 3;
        for (int i = 0; i < count_; i++) {
            Image& image = images_[i];
            XrSwapchainCreateInfo info{XR_TYPE_SWAPCHAIN_CREATE_INFO};
            info.createFlags = XR_SWAPCHAIN_CREATE_STATIC_IMAGE_BIT;
            info.usageFlags = XR_SWAPCHAIN_USAGE_SAMPLED_BIT | XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT |
                              XR_SWAPCHAIN_USAGE_TRANSFER_DST_BIT;
            info.format = GL_SRGB8_ALPHA8;
            info.sampleCount = 1;
            info.width = info.height = static_cast<uint32_t>(face_);
            info.faceCount = 6;
            info.arraySize = 1;
            info.mipCount = 1;
            XrResult result = xrCreateSwapchain(session, &info, &image.swapchain);
            if (XR_FAILED(result)) {
                LOGE("Couldn't create a %d² cube swapchain: %d", face_, result);
                destroySwapchains();
                state_ = Failed;
                return false;
            }
            XrSwapchainImageOpenGLESKHR gl{XR_TYPE_SWAPCHAIN_IMAGE_OPENGL_ES_KHR};
            uint32_t count = 0;
            xrEnumerateSwapchainImages(image.swapchain, 1, &count, reinterpret_cast<XrSwapchainImageBaseHeader*>(&gl));
            image.texture = gl.image;
            uint32_t index = 0;
            XrSwapchainImageAcquireInfo acquire{XR_TYPE_SWAPCHAIN_IMAGE_ACQUIRE_INFO};
            xrAcquireSwapchainImage(image.swapchain, &acquire, &index);
            XrSwapchainImageWaitInfo wait{XR_TYPE_SWAPCHAIN_IMAGE_WAIT_INFO};
            wait.timeout = XR_INFINITE_DURATION;
            xrWaitSwapchainImage(image.swapchain, &wait);
        }
        uploaded_ = 0;
        state_ = Uploading;
        return false;
    }
    if (state_ != Uploading) return false;

    // One face of one image per frame (each ~26 MB, 2–6 ms to hand to the driver), so no frame is late.
    int imageIndex = uploaded_ / 6, faceIndex = uploaded_ % 6;
    Image& image = images_[imageIndex];
    glBindTexture(GL_TEXTURE_CUBE_MAP, image.texture);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
    glPixelStorei(GL_UNPACK_ROW_LENGTH, image.width);
    glPixelStorei(GL_UNPACK_SKIP_PIXELS, (faceIndex % 3) * face_);
    glPixelStorei(GL_UNPACK_SKIP_ROWS, (faceIndex / 3) * face_);
    glTexSubImage2D(GL_TEXTURE_CUBE_MAP_POSITIVE_X + faceIndex, 0, 0, 0, face_, face_, GL_RGBA, GL_UNSIGNED_BYTE,
                    image.pixels.data());
    glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
    glPixelStorei(GL_UNPACK_SKIP_PIXELS, 0);
    glPixelStorei(GL_UNPACK_SKIP_ROWS, 0);
    glBindTexture(GL_TEXTURE_CUBE_MAP, 0);
    if (++uploaded_ % 6 == 0) {  // this image is complete
        glFlush();
        XrSwapchainImageReleaseInfo release{XR_TYPE_SWAPCHAIN_IMAGE_RELEASE_INFO};
        xrReleaseSwapchainImage(image.swapchain, &release);
        discard(image.pixels);
    }
    if (uploaded_ == 6 * count_) {
        state_ = Ready;
        LOGI("Surroundings %s ready (%d² faces)", name_.c_str(), face_);
        return true;
    }
    return false;
}
