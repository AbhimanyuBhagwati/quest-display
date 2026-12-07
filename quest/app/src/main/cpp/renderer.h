// The little the theater draws itself besides the cinema (cinema.h): a faint floor grid, controller rays, and the
// cursor images. Screens and the menu are compositor layers, not drawn here.
#pragma once

#include <GLES3/gl3.h>

#include "xmath.h"

class Renderer {
public:
    bool init();

    /// Starts drawing one eye into `framebuffer` (clearing its colour and depth). Transparent when passthrough
    /// shows through.
    void beginEye(GLuint framebuffer, int width, int height, bool transparent);
    /// Finishes the eye: its depth buffer is dropped rather than written back.
    void endEye();
    void drawFloor(const M4& viewProjection, V3 eye, float floorY);
    /// A soft line from `from` to `to`, turned to face `eye`.
    void drawRay(const M4& viewProjection, V3 eye, V3 from, V3 to, V3 color);
    enum Shape { Cursor = 0, Bar = 1, Corner = 2 };
    /// Fills the current framebuffer with one of the handle images (premultiplied alpha): the cursor dot,
    /// the move bar under a screen, or a resize bracket (drawn for the bottom-right corner).
    void drawShape(Shape shape, int width, int height);

private:
    GLuint floorProgram_ = 0, rayProgram_ = 0, shapeProgram_ = 0;
    GLuint floorBuffer_ = 0, rayBuffer_ = 0, quadBuffer_ = 0;
    GLuint vertexArray_ = 0;
};
