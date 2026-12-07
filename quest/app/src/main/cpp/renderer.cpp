#include "renderer.h"

#include <android/log.h>

#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "QuestTheater", __VA_ARGS__)

namespace {

GLuint compile(GLenum type, const char* source) {
    GLuint shader = glCreateShader(type);
    glShaderSource(shader, 1, &source, nullptr);
    glCompileShader(shader);
    GLint ok = 0;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        char log[1024];
        glGetShaderInfoLog(shader, sizeof(log), nullptr, log);
        LOGE("Shader compile failed: %s", log);
    }
    return shader;
}

GLuint link(const char* vertex, const char* fragment) {
    GLuint program = glCreateProgram();
    glAttachShader(program, compile(GL_VERTEX_SHADER, vertex));
    glAttachShader(program, compile(GL_FRAGMENT_SHADER, fragment));
    glLinkProgram(program);
    GLint ok = 0;
    glGetProgramiv(program, GL_LINK_STATUS, &ok);
    if (!ok) {
        char log[1024];
        glGetProgramInfoLog(program, sizeof(log), nullptr, log);
        LOGE("Shader link failed: %s", log);
    }
    return program;
}

const char* kFloorVertex = R"(#version 300 es
layout(location = 0) in vec3 position;
uniform mat4 viewProjection;
out vec3 world;
void main() {
    world = position;
    gl_Position = viewProjection * vec4(position, 1.0);
})";

// Metre grid that fades out with distance, so the dark room has a sense of floor without being lit.
const char* kFloorFragment = R"(#version 300 es
precision highp float;
in vec3 world;
uniform vec3 eye;
out vec4 color;
void main() {
    vec2 coord = world.xz;
    vec2 grid = abs(fract(coord - 0.5) - 0.5) / fwidth(coord);
    float line = 1.0 - min(min(grid.x, grid.y), 1.0);
    float fade = exp(-length(world.xz - eye.xz) * 0.22);
    float alpha = line * 0.28 * fade;
    color = vec4(vec3(0.42, 0.46, 0.56) * alpha, alpha);
})";

const char* kRayVertex = R"(#version 300 es
layout(location = 0) in vec3 position;
layout(location = 1) in vec2 ts;
uniform mat4 viewProjection;
out vec2 v;
void main() {
    v = ts;
    gl_Position = viewProjection * vec4(position, 1.0);
})";

// x = 0 at the hand, 1 at the end; y = -1..1 across the ray, for soft edges.
const char* kRayFragment = R"(#version 300 es
precision mediump float;
in vec2 v;
uniform vec3 tint;
out vec4 color;
void main() {
    float alpha = (1.0 - v.x * 0.8) * smoothstep(1.0, 0.2, abs(v.y)) * 0.75;
    color = vec4(tint * alpha, alpha);
})";

const char* kQuadVertex = R"(#version 300 es
layout(location = 0) in vec2 position;
out vec2 uv;
void main() {
    uv = position;
    gl_Position = vec4(position, 0.0, 1.0);
})";

// The handle images, as signed distances so their edges stay smooth at any size:
// 0 = cursor (white dot, dark rim), 1 = move bar (pill), 2 = resize bracket for a bottom-right corner.
const char* kShapeFragment = R"(#version 300 es
precision mediump float;
in vec2 uv;
uniform int shape;
uniform float aspect;
out vec4 color;
float segment(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a, ba = b - a;
    return length(pa - ba * clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0));
}
void main() {
    if (shape == 0) {
        float r = length(uv);
        float e = fwidth(r);
        float dot = 1.0 - smoothstep(0.55 - e, 0.55 + e, r);
        float rim = 1.0 - smoothstep(0.8 - e, 0.8 + e, r);
        float alpha = max(dot, rim * 0.6);
        color = vec4(mix(vec3(0.05), vec3(1.0), dot) * alpha, alpha);
    } else if (shape == 1) {
        vec2 p = vec2(uv.x * aspect, uv.y);
        float d = length(max(abs(p) - vec2(aspect - 1.0, 0.0), 0.0)) - 0.75;
        float e = fwidth(d);
        float alpha = (1.0 - smoothstep(-e, e, d)) * 0.9;
        color = vec4(vec3(0.93) * alpha, alpha);
    } else {
        vec2 corner = vec2(0.55, -0.55);
        float d = min(segment(uv, corner, vec2(0.55, 0.4)), segment(uv, corner, vec2(-0.4, -0.55)));
        float e = fwidth(d);
        float stroke = 1.0 - smoothstep(0.15 - e, 0.15 + e, d);
        float rim = 1.0 - smoothstep(0.26 - e, 0.26 + e, d);
        float alpha = max(stroke, rim * 0.55);
        color = vec4(mix(vec3(0.05), vec3(1.0), stroke) * alpha, alpha);
    }
})";

}  // namespace

bool Renderer::init() {
    floorProgram_ = link(kFloorVertex, kFloorFragment);
    rayProgram_ = link(kRayVertex, kRayFragment);
    shapeProgram_ = link(kQuadVertex, kShapeFragment);

    glGenVertexArrays(1, &vertexArray_);
    glBindVertexArray(vertexArray_);

    const float s = 30.0f;  // floor half-size in metres; y is set per draw
    const float floor[] = {-s, 0, -s, s, 0, -s, -s, 0, s, s, 0, s};
    glGenBuffers(1, &floorBuffer_);
    glBindBuffer(GL_ARRAY_BUFFER, floorBuffer_);
    glBufferData(GL_ARRAY_BUFFER, sizeof(floor), floor, GL_STATIC_DRAW);

    glGenBuffers(1, &rayBuffer_);

    const float quad[] = {-1, -1, 1, -1, -1, 1, 1, 1};
    glGenBuffers(1, &quadBuffer_);
    glBindBuffer(GL_ARRAY_BUFFER, quadBuffer_);
    glBufferData(GL_ARRAY_BUFFER, sizeof(quad), quad, GL_STATIC_DRAW);
    return glGetError() == GL_NO_ERROR;
}

void Renderer::beginEye(GLuint framebuffer, int width, int height, bool transparent) {
    glBindFramebuffer(GL_FRAMEBUFFER, framebuffer);
    glViewport(0, 0, width, height);
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_CULL_FACE);
    glEnable(GL_BLEND);
    glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);  // everything here is premultiplied
    glClearColor(0, 0, 0, transparent ? 0.0f : 1.0f);
    glDepthMask(GL_TRUE);
    glClearDepthf(1.0f);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
    glBindVertexArray(vertexArray_);
}

void Renderer::endEye() {
    // Depth is only needed while drawing: don't have the GPU write it out to memory.
    const GLenum depth = GL_DEPTH_ATTACHMENT;
    glInvalidateFramebuffer(GL_FRAMEBUFFER, 1, &depth);
}

void Renderer::drawFloor(const M4& viewProjection, V3 eye, float floorY) {
    M4 lift{{1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, floorY, 0, 1}};
    M4 mvp = mul(viewProjection, lift);
    glUseProgram(floorProgram_);
    glUniformMatrix4fv(glGetUniformLocation(floorProgram_, "viewProjection"), 1, GL_FALSE, mvp.m);
    glUniform3f(glGetUniformLocation(floorProgram_, "eye"), eye.x, eye.y - floorY, eye.z);
    glBindBuffer(GL_ARRAY_BUFFER, floorBuffer_);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 0, nullptr);
    glDisableVertexAttribArray(1);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}

void Renderer::drawRay(const M4& viewProjection, V3 eye, V3 from, V3 to, V3 color) {
    V3 along = normalize(to - from);
    V3 side = normalize(cross(along, eye - from)) * 0.0035f;
    const float vertices[] = {
        // position                                         t   s
        from.x - side.x, from.y - side.y, from.z - side.z, 0, -1,
        from.x + side.x, from.y + side.y, from.z + side.z, 0, 1,
        to.x - side.x, to.y - side.y, to.z - side.z, 1, -1,
        to.x + side.x, to.y + side.y, to.z + side.z, 1, 1,
    };
    glUseProgram(rayProgram_);
    glUniformMatrix4fv(glGetUniformLocation(rayProgram_, "viewProjection"), 1, GL_FALSE, viewProjection.m);
    glUniform3f(glGetUniformLocation(rayProgram_, "tint"), color.x, color.y, color.z);
    glBindBuffer(GL_ARRAY_BUFFER, rayBuffer_);
    glBufferData(GL_ARRAY_BUFFER, sizeof(vertices), vertices, GL_STREAM_DRAW);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 3, GL_FLOAT, GL_FALSE, 5 * sizeof(float), nullptr);
    glEnableVertexAttribArray(1);
    glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, 5 * sizeof(float), reinterpret_cast<void*>(3 * sizeof(float)));
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}

void Renderer::drawShape(Shape shape, int width, int height) {
    glViewport(0, 0, width, height);
    glDisable(GL_BLEND);
    glClearColor(0, 0, 0, 0);
    glClear(GL_COLOR_BUFFER_BIT);
    glBindVertexArray(vertexArray_);
    glUseProgram(shapeProgram_);
    glUniform1i(glGetUniformLocation(shapeProgram_, "shape"), shape);
    glUniform1f(glGetUniformLocation(shapeProgram_, "aspect"), static_cast<float>(width) / height);
    glBindBuffer(GL_ARRAY_BUFFER, quadBuffer_);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, nullptr);
    glDisableVertexAttribArray(1);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
}

