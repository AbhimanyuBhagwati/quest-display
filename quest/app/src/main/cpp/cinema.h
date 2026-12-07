// The Cinema theme: a stadium-seated movie theater around the viewer, built from code (no downloaded assets).
//
// Everything is in "anchor" space: the viewer's eyes at the origin looking down -Z, the floor of their own row
// at `floorY`. The theater places the anchor in the room (a yaw and a position) when the theme is chosen, and
// puts the main screen on the big screen at the front.
#pragma once

#include <GLES3/gl3.h>

#include "xmath.h"

/// What changes from frame to frame, all in anchor space.
struct CinemaFrame {
    V3 eye;
    /// The main screen lights the room: its centre and half-size vectors (along its width and height).
    V3 screenCenter, screenRight, screenUp;
    /// Its average brightness (linear, 0–1). 0 when nothing is playing.
    float screenRadiance = 0;
    /// The white screen surface left visible at the front (half width and height). When the main screen sits
    /// on it, this shrinks to just behind the picture, so black masking frames the picture at any aspect ratio.
    float matteHalfWidth = 0, matteHalfHeight = 0;
    /// Scales every light in the room (1 = as designed).
    float exposure = 1;
};

class Cinema {
public:
    // The big screen, in anchor space: 12.8 m ahead, centre a little below eye level. A main screen put there
    // spans ~48° of view, about a middle seat in a real cinema.
    static constexpr float kScreenWidth = 11.5f, kScreenHeight = 7.2f;
    static constexpr float kScreenCenterY = -0.25f, kScreenZ = -12.8f;

    /// Builds the auditorium and its shader (needs the GL context). `srgbTarget`: the eye images store sRGB.
    bool init(float floorY, bool srgbTarget);

    /// Draws the auditorium into the current framebuffer, which needs a depth buffer. `model` places anchor
    /// space in the world. Leaves depth testing and culling off, blending on, and the vertex array as it was.
    void draw(const M4& viewProjection, const M4& model, const CinemaFrame& frame);

private:
    GLuint program_ = 0, vertexArray_ = 0, vertexBuffer_ = 0, indexBuffer_ = 0;
    GLsizei indexCount_ = 0;
    GLint mvp_ = -1, eye_ = -1, screenCenter_ = -1, screenRight_ = -1, screenUp_ = -1, screenRadiance_ = -1,
          matte_ = -1, exposure_ = -1;
};
