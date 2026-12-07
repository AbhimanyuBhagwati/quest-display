// The Cinema theme's auditorium, generated at start-up and drawn in one call, lit the way a cinema is during a
// film: the screen's glow (an exact area light, with the rows of seats shading the floor and each other),
// warm wall sconces throwing scallops up and down the walls, amber step lights in the aisles, a cove light
// along the ceiling and footlights washing the curtains. Detail (carpet, stitching, wood grain, wall panels,
// a starry ceiling) is drawn by the shader and fades to its average before it can shimmer.
#include "cinema.h"

#include <android/log.h>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <string>
#include <utility>
#include <vector>

#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, "QuestTheater", __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "QuestTheater", __VA_ARGS__)

namespace {

// Layout, in anchor space (metres, -Z towards the screen). The viewer sits in the middle of row 0.
constexpr float kRowDepth = 1.05f;   // row to row
constexpr float kRiser = 0.36f;      // each row this much above the one in front: stadium seating
constexpr float kRowZ0 = 0.2f;       // middle of the viewer's row
constexpr int kFirstRow = -9, kLastRow = 3;
constexpr int kSeatsEachSide = 11;   // 23 seats a row
constexpr float kSeatPitch = 0.62f;
constexpr float kBlockHalf = 7.25f;  // the seats; stepped aisles from here out to the walls
constexpr float kHalfWidth = 9.0f;
constexpr float kFrontWall = -12.85f, kBackWall = 5.4f, kCeiling = 5.6f;
constexpr float kStageFront = -12.1f, kStageHeight = 0.5f;
constexpr float kCurtainInner = 6.3f, kValanceBottom = 3.8f;
constexpr int kSconces = 5;
constexpr float kSconceZ0 = -10.2f, kSconceStep = 3.1f, kSconceLift = 2.3f;  // lift: above the aisle floor
constexpr float kDoorZ = -11.45f;

enum Material { Carpet, Fabric, Plastic, Wall, Wood, Masking, Curtain, Ceiling, Emissive, Exit, Booth, Stage, Metal };

float smoothstep(float a, float b, float x) {
    float t = std::clamp((x - a) / (b - a), 0.0f, 1.0f);
    return t * t * (3 - 2 * t);
}

float hash(int n) {
    auto x = static_cast<uint32_t>(n) * 747796405u + 2891336453u;
    x = ((x >> ((x >> 28) + 4)) ^ x) * 277803737u;
    x = (x >> 22) ^ x;
    return static_cast<float>(x & 0xffffff) / 16777216.0f;
}

float rowFloor(float floorY, int row) {
    return floorY + static_cast<float>(std::clamp(row, kFirstRow - 1, kLastRow)) * kRiser;
}
float rowFront(int row) { return kRowZ0 + static_cast<float>(row) * kRowDepth - kRowDepth / 2; }

/// The aisle floor at `z`: two steps to each row.
float aisleFloor(float floorY, float z) {
    int step = static_cast<int>(std::floor((z - kRowZ0) / (kRowDepth / 2) + 1));
    int row = static_cast<int>(std::floor(static_cast<float>(step) / 2));
    if (row < kFirstRow) return rowFloor(floorY, kFirstRow - 1);
    if (row > kLastRow) return rowFloor(floorY, kLastRow);
    return rowFloor(floorY, row) - ((step & 1) == 0 ? kRiser / 2 : 0);
}

std::vector<V3> sconcePositions(float floorY) {  // the right-hand wall's; the left mirrors them
    std::vector<V3> positions;
    for (int k = 0; k < kSconces; k++) {
        float z = kSconceZ0 + static_cast<float>(k) * kSconceStep;
        positions.push_back({kHalfWidth - 0.07f, aisleFloor(floorY, z) + kSconceLift, z});
    }
    return positions;
}

struct Vertex {
    float position[3], normal[3], color[3], material, occlusion;
};

class Builder {
public:
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    V3 color{1, 1, 1};
    Material material = Carpet;

    void set(Material m, V3 c) {
        material = m;
        color = c;
    }

    uint32_t vertex(V3 p, V3 n, float occlusion = 1, V3 c = {-1, 0, 0}) {
        if (c.x < 0) c = color;
        vertices.push_back({{p.x, p.y, p.z}, {n.x, n.y, n.z}, {c.x, c.y, c.z}, static_cast<float>(material), occlusion});
        return static_cast<uint32_t>(vertices.size() - 1);
    }

    /// Adds a triangle wound to face the way its normals point, so back faces can be culled.
    void triangle(uint32_t a, uint32_t b, uint32_t c) {
        V3 pa = position(a), pb = position(b), pc = position(c);
        V3 face = cross(pb - pa, pc - pa);
        if (dot(face, face) < 1e-14f) return;  // degenerate (rounded boxes have some at their poles)
        if (dot(face, normal(a) + normal(b) + normal(c)) < 0) std::swap(b, c);
        indices.insert(indices.end(), {a, b, c});
    }

    /// A flat quad, corners in order around it; `low` is the occlusion at the first two corners.
    void quad(V3 a, V3 b, V3 c, V3 d, V3 n, float low = 1, float high = 1) {
        uint32_t i = vertex(a, n, low), j = vertex(b, n, low), k = vertex(c, n, high), l = vertex(d, n, high);
        triangle(i, j, k);
        triangle(i, k, l);
    }

    /// A quad whose vertex colours carry texture coordinates (0,0)…(1,1) from `a` round to `d`, and `flag`.
    void mappedQuad(V3 a, V3 b, V3 c, V3 d, V3 n, float flag = 0) {
        uint32_t i = vertex(a, n, 1, {0, 0, flag}), j = vertex(b, n, 1, {1, 0, flag});
        uint32_t k = vertex(c, n, 1, {1, 1, flag}), l = vertex(d, n, 1, {0, 1, flag});
        triangle(i, j, k);
        triangle(i, k, l);
    }

    void box(V3 center, V3 half) {
        V3 lo = center - half, hi = center + half;
        quad({hi.x, lo.y, lo.z}, {hi.x, lo.y, hi.z}, {hi.x, hi.y, hi.z}, {hi.x, hi.y, lo.z}, {1, 0, 0});
        quad({lo.x, lo.y, lo.z}, {lo.x, lo.y, hi.z}, {lo.x, hi.y, hi.z}, {lo.x, hi.y, lo.z}, {-1, 0, 0});
        quad({lo.x, lo.y, hi.z}, {hi.x, lo.y, hi.z}, {hi.x, hi.y, hi.z}, {lo.x, hi.y, hi.z}, {0, 0, 1});
        quad({lo.x, lo.y, lo.z}, {hi.x, lo.y, lo.z}, {hi.x, hi.y, lo.z}, {lo.x, hi.y, lo.z}, {0, 0, -1});
        quad({lo.x, hi.y, lo.z}, {hi.x, hi.y, lo.z}, {hi.x, hi.y, hi.z}, {lo.x, hi.y, hi.z}, {0, 1, 0});
        quad({lo.x, lo.y, lo.z}, {hi.x, lo.y, lo.z}, {hi.x, lo.y, hi.z}, {lo.x, lo.y, hi.z}, {0, -1, 0});
    }

    /// A box with rounded edges and corners (a box grown by a sphere), `segments` per quarter circle, tipped
    /// back by `tilt` radians about its x axis (top towards +z).
    void roundedBox(V3 center, V3 half, float radius, int segments, float tilt = 0) {
        float r = std::min({radius, half.x, half.y, half.z});
        V3 inner = half - V3{r, r, r};
        float ct = std::cos(tilt), st = std::sin(tilt);
        auto turn = [&](V3 v) { return V3{v.x, v.y * ct - v.z * st, v.y * st + v.z * ct}; };
        const int s = std::max(segments, 1), columns = 4 * (s + 1), rows = 2 * (s + 1);
        auto base = static_cast<uint32_t>(vertices.size());
        for (int row = 0; row < rows; row++) {
            bool top = row <= s;
            float phi = 0.5f * 3.14159265f * static_cast<float>(top ? row : row - 1) / static_cast<float>(s);
            for (int q = 0; q < 4; q++)
                for (int k = 0; k <= s; k++) {
                    float theta = 0.5f * 3.14159265f * (static_cast<float>(q) + static_cast<float>(k) / static_cast<float>(s));
                    V3 n{std::sin(phi) * std::cos(theta), std::cos(phi), std::sin(phi) * std::sin(theta)};
                    V3 corner{q == 0 || q == 3 ? inner.x : -inner.x, top ? inner.y : -inner.y,
                              q < 2 ? inner.z : -inner.z};
                    vertex(center + turn(corner + n * r), turn(n));
                }
        }
        for (int row = 0; row + 1 < rows; row++)
            for (int c = 0; c < columns; c++) {
                uint32_t a = base + row * columns + c, b = base + row * columns + (c + 1) % columns;
                triangle(a, b, b + columns);
                triangle(a, b + columns, a + columns);
            }
        uint32_t last = base + (rows - 1) * columns;  // the flat top and bottom
        auto cornerOf = [&](uint32_t start, int q) { return start + q * (s + 1); };
        triangle(cornerOf(base, 0), cornerOf(base, 1), cornerOf(base, 2));
        triangle(cornerOf(base, 0), cornerOf(base, 2), cornerOf(base, 3));
        triangle(cornerOf(last, 0), cornerOf(last, 1), cornerOf(last, 2));
        triangle(cornerOf(last, 0), cornerOf(last, 2), cornerOf(last, 3));
    }

    /// Darkens what was added since `start` near the floor at `floorY` and where it faces down: a stand-in for
    /// ambient occlusion.
    void groundOcclusion(size_t start, float floorY) {
        for (size_t i = start; i < vertices.size(); i++) {
            Vertex& v = vertices[i];
            float near = smoothstep(0.0f, 0.55f, v.position[1] - floorY);
            v.occlusion *= (0.35f + 0.65f * near) * (0.6f + 0.4f * (v.normal[1] * 0.5f + 0.5f));
        }
    }

    /// Pleated velvet facing +z: a sheet rippled in z by two mixed frequencies, so the folds look hung, not
    /// stamped. Deeper folds get darker.
    void pleats(float x0, float x1, float y0, float y1, float z, float depth, float period) {
        const float k = 2 * 3.14159265f / period;
        int columns = std::max(2, static_cast<int>(std::ceil(std::fabs(x1 - x0) / period * 10)));
        uint32_t previousBottom = 0, previousTop = 0;
        for (int i = 0; i <= columns; i++) {
            float x = x0 + (x1 - x0) * static_cast<float>(i) / static_cast<float>(columns);
            float offset = depth * (std::sin(k * x) + 0.35f * std::sin(1.87f * k * x + 1.3f));
            float slope = depth * k * (std::cos(k * x) + 0.35f * 1.87f * std::cos(1.87f * k * x + 1.3f));
            V3 n = normalize({-slope, 0, 1});
            float fold = 0.5f + 0.5f * (offset / (depth * 1.35f) * 0.5f + 0.5f);
            uint32_t bottom = vertex({x, y0, z + offset}, n, fold * 0.75f), top = vertex({x, y1, z + offset}, n, fold);
            if (i > 0) {
                triangle(previousBottom, bottom, top);
                triangle(previousBottom, top, previousTop);
            }
            previousBottom = bottom;
            previousTop = top;
        }
    }

private:
    V3 position(uint32_t i) const { return {vertices[i].position[0], vertices[i].position[1], vertices[i].position[2]}; }
    V3 normal(uint32_t i) const { return {vertices[i].normal[0], vertices[i].normal[1], vertices[i].normal[2]}; }
};

const V3 kCarpet{0.05f, 0.026f, 0.032f};
const V3 kVelvet{0.36f, 0.032f, 0.04f};
const V3 kWalnut{0.13f, 0.065f, 0.033f};
const V3 kBronze{0.32f, 0.21f, 0.11f};
const V3 kBlackPlastic{0.02f, 0.019f, 0.019f};

void seatRow(Builder& b, float floorY, int row) {
    float y0 = rowFloor(floorY, row), zc = kRowZ0 + static_cast<float>(row) * kRowDepth;
    int distance = std::abs(row);
    int segments = distance == 0 ? 3 : (distance <= 3 ? 2 : 1);  // rounder where you can see them up close
    size_t start = b.vertices.size();
    for (int k = -kSeatsEachSide; k <= kSeatsEachSide; k++) {
        if (row == 0 && k == 0) continue;  // the viewer's own seat (its armrests stay)
        float x = static_cast<float>(k) * kSeatPitch;
        b.set(Fabric, kVelvet * (0.92f + 0.16f * hash(row * 31 + k)));
        size_t seat = b.vertices.size();
        b.roundedBox({x, y0 + 0.43f, zc - 0.03f}, {0.25f, 0.075f, 0.25f}, 0.07f, segments);
        b.roundedBox({x, y0 + 0.82f, zc + 0.30f}, {0.25f, 0.37f, 0.085f}, 0.08f, segments, 0.17f);
        for (size_t i = seat; i < b.vertices.size(); i++) {  // the crease between cushion and back
            Vertex& v = b.vertices[i];
            float dy = v.position[1] - (y0 + 0.5f), dz = v.position[2] - (zc + 0.2f);
            v.occlusion *= 0.5f + 0.5f * smoothstep(0.0f, 0.18f, std::sqrt(dy * dy + dz * dz));
        }
    }
    for (int k = -kSeatsEachSide; k <= kSeatsEachSide + 1; k++) {
        float x = (static_cast<float>(k) - 0.5f) * kSeatPitch;
        if (k == -kSeatsEachSide || k == kSeatsEachSide + 1) {  // row ends: a walnut end panel
            b.set(Wood, kWalnut * 1.15f);
            b.roundedBox({x + (x > 0 ? 0.02f : -0.02f), y0 + 0.37f, zc + 0.04f}, {0.04f, 0.37f, 0.34f}, 0.035f,
                         std::max(segments, 2));
            continue;
        }
        b.set(Plastic, {0.03f, 0.026f, 0.026f});
        b.roundedBox({x, y0 + 0.31f, zc + 0.03f}, {0.035f, 0.31f, 0.24f}, 0.02f, 1);  // standard
        b.set(Plastic, kBlackPlastic);
        b.roundedBox({x, y0 + 0.665f, zc + 0.02f}, {0.05f, 0.035f, 0.29f}, 0.032f, segments);  // armrest
    }
    b.groundOcclusion(start, y0);
}

void floors(Builder& b, float floorY) {
    const V3 up{0, 1, 0}, front{0, 0, -1};
    const float yFront = rowFloor(floorY, kFirstRow - 1), yBack = rowFloor(floorY, kLastRow);
    for (int r = kFirstRow; r <= kLastRow; r++) {
        float y = rowFloor(floorY, r), below = rowFloor(floorY, r - 1), yMid = y - kRiser / 2;
        float z0 = rowFront(r), zMid = z0 + kRowDepth / 2, z1 = z0 + kRowDepth;
        b.set(Carpet, kCarpet);
        b.quad({-kBlockHalf, y, z0}, {kBlockHalf, y, z0}, {kBlockHalf, y, z1}, {-kBlockHalf, y, z1}, up);
        b.quad({-kBlockHalf, below, z0}, {kBlockHalf, below, z0}, {kBlockHalf, y, z0}, {-kBlockHalf, y, z0}, front, 0.55f);
        for (float side : {-1.0f, 1.0f}) {
            float xa = side * kBlockHalf, xb = side * kHalfWidth;
            b.set(Carpet, kCarpet);
            b.quad({xa, yMid, z0}, {xb, yMid, z0}, {xb, yMid, zMid}, {xa, yMid, zMid}, up);
            b.quad({xa, below, z0}, {xb, below, z0}, {xb, yMid, z0}, {xa, yMid, z0}, front, 0.6f);
            b.quad({xa, y, zMid}, {xb, y, zMid}, {xb, y, z1}, {xa, y, z1}, up);
            b.quad({xa, yMid, zMid}, {xb, yMid, zMid}, {xb, y, zMid}, {xa, y, zMid}, front, 0.6f);
            b.quad({xa, yMid, z0}, {xa, yMid, zMid}, {xa, y, zMid}, {xa, y, z0}, {side, 0, 0}, 0.6f);
            // An LED strip under each step's nose: the light you find your way out by.
            b.set(Emissive, V3{1.0f, 0.5f, 0.16f} * 0.9f);
            for (auto [ze, ye] : {std::pair{z0, yMid}, std::pair{zMid, y}}) {
                float a = xa + side * 0.08f, c = xb - side * 0.08f;
                b.quad({a, ye - 0.032f, ze - 0.003f}, {c, ye - 0.032f, ze - 0.003f}, {c, ye - 0.014f, ze - 0.003f},
                       {a, ye - 0.014f, ze - 0.003f}, front);
            }
        }
    }
    b.set(Carpet, kCarpet);
    b.quad({-kHalfWidth, yFront, kStageFront}, {kHalfWidth, yFront, kStageFront}, {kHalfWidth, yFront, rowFront(kFirstRow)},
           {-kHalfWidth, yFront, rowFront(kFirstRow)}, up, 0.6f);
    float behind = rowFront(kLastRow) + kRowDepth;
    b.quad({-kHalfWidth, yBack, behind}, {kHalfWidth, yBack, behind}, {kHalfWidth, yBack, kBackWall},
           {-kHalfWidth, yBack, kBackWall}, up, 1, 0.6f);

    // The stage, and the black masking wall the screen hangs on.
    float stageTop = yFront + kStageHeight;
    b.set(Stage, {0.05f, 0.034f, 0.024f});
    b.quad({-kHalfWidth, stageTop, kFrontWall}, {kHalfWidth, stageTop, kFrontWall}, {kHalfWidth, stageTop, kStageFront},
           {-kHalfWidth, stageTop, kStageFront}, up, 0.6f);
    b.set(Stage, {0.014f, 0.012f, 0.012f});
    b.quad({-kHalfWidth, yFront, kStageFront}, {kHalfWidth, yFront, kStageFront}, {kHalfWidth, stageTop, kStageFront},
           {-kHalfWidth, stageTop, kStageFront}, {0, 0, 1}, 0.7f);
    b.set(Masking, {0.007f, 0.007f, 0.008f});
    b.quad({-kHalfWidth, stageTop, kFrontWall}, {kHalfWidth, stageTop, kFrontWall}, {kHalfWidth, kCeiling, kFrontWall},
           {-kHalfWidth, kCeiling, kFrontWall}, {0, 0, 1});
}

void walls(Builder& b, float floorY) {
    struct Segment {
        float z0, z1, floor;
    };
    const float yFront = rowFloor(floorY, kFirstRow - 1), yBack = rowFloor(floorY, kLastRow);
    std::vector<Segment> segments{{kFrontWall, rowFront(kFirstRow), yFront}};
    for (int r = kFirstRow; r <= kLastRow; r++) {
        float z0 = rowFront(r), zMid = z0 + kRowDepth / 2;
        segments.push_back({z0, zMid, rowFloor(floorY, r) - kRiser / 2});
        segments.push_back({zMid, z0 + kRowDepth, rowFloor(floorY, r)});
    }
    segments.push_back({rowFront(kLastRow) + kRowDepth, kBackWall, yBack});

    // Side walls: a walnut wainscot that steps up with the aisle, a rail, then fabric acoustic panels.
    for (float side : {-1.0f, 1.0f}) {
        const V3 inward{-side, 0, 0};
        const float x = side * kHalfWidth;
        for (const auto& s : segments) {
            float top = s.floor + 1.0f, xw = x - side * 0.015f;
            b.set(Wood, kWalnut);
            b.quad({xw, s.floor, s.z0}, {xw, s.floor, s.z1}, {xw, top, s.z1}, {xw, top, s.z0}, inward, 0.6f);
            b.set(Wood, kWalnut * 1.25f);
            b.box({x - side * 0.03f, top + 0.025f, (s.z0 + s.z1) / 2}, {0.03f, 0.025f, (s.z1 - s.z0) / 2});
            b.set(Wall, {0.07f, 0.052f, 0.047f});
            b.quad({x, top + 0.05f, s.z0}, {x, top + 0.05f, s.z1}, {x, kCeiling, s.z1}, {x, kCeiling, s.z0}, inward);
        }
        // The ledge hiding the cove light, along the top of the wall.
        b.set(Wall, {0.09f, 0.07f, 0.06f});
        b.box({side * (kHalfWidth - 0.14f), kCeiling - 0.4f, (kFrontWall + kBackWall) / 2},
              {0.14f, 0.03f, (kBackWall - kFrontWall) / 2});
    }

    // Back wall, with the projection booth's windows.
    const V3 forward{0, 0, -1};
    b.set(Wood, kWalnut);
    b.quad({-kHalfWidth, yBack, kBackWall - 0.015f}, {kHalfWidth, yBack, kBackWall - 0.015f},
           {kHalfWidth, yBack + 1.0f, kBackWall - 0.015f}, {-kHalfWidth, yBack + 1.0f, kBackWall - 0.015f}, forward, 0.6f);
    b.set(Wood, kWalnut * 1.25f);
    b.box({0, yBack + 1.025f, kBackWall - 0.03f}, {kHalfWidth, 0.025f, 0.03f});
    b.set(Wall, {0.07f, 0.052f, 0.047f});
    b.quad({-kHalfWidth, yBack + 1.05f, kBackWall}, {kHalfWidth, yBack + 1.05f, kBackWall},
           {kHalfWidth, kCeiling, kBackWall}, {-kHalfWidth, kCeiling, kBackWall}, forward);
    b.set(Booth, {0, 0, 0});
    for (float side : {-1.0f, 1.0f}) {
        float inner = side * 0.5f, outer = side * 1.6f, z = kBackWall - 0.004f;
        b.mappedQuad({outer, 3.7f, z}, {inner, 3.7f, z}, {inner, 4.35f, z}, {outer, 4.35f, z}, forward, side > 0 ? 1 : 0);
    }

    // Ceiling.
    b.set(Ceiling, {0.022f, 0.022f, 0.027f});
    b.quad({-kHalfWidth, kCeiling, kFrontWall}, {kHalfWidth, kCeiling, kFrontWall}, {kHalfWidth, kCeiling, kBackWall},
           {-kHalfWidth, kCeiling, kBackWall}, {0, -1, 0});
}

void drapes(Builder& b, float floorY) {
    const float stageTop = rowFloor(floorY, kFirstRow - 1) + kStageHeight;
    b.set(Curtain, {0.42f, 0.03f, 0.04f});
    for (float side : {-1.0f, 1.0f})
        b.pleats(side * kCurtainInner, side * kHalfWidth, stageTop, kValanceBottom + 0.3f, kFrontWall + 0.3f, 0.07f, 0.24f);
    b.pleats(-kHalfWidth, kHalfWidth, kValanceBottom, kCeiling, kFrontWall + 0.5f, 0.05f, 0.32f);  // valance
    b.set(Metal, {0.6f, 0.42f, 0.16f});                                                         // its gold trim
    b.box({0, kValanceBottom + 0.02f, kFrontWall + 0.59f}, {kHalfWidth, 0.035f, 0.02f});
}

void fixtures(Builder& b, float floorY, const std::vector<V3>& sconces) {
    const float yFront = rowFloor(floorY, kFirstRow - 1);
    for (float side : {-1.0f, 1.0f}) {
        const V3 inward{-side, 0, 0};
        const float wall = side * kHalfWidth;
        for (const V3& s : sconces) {  // frosted glass between bronze caps
            float x = side * s.x;
            b.set(Metal, kBronze);
            b.box({wall - side * 0.006f, s.y, s.z}, {0.006f, 0.26f, 0.11f});
            b.roundedBox({x, s.y + 0.2f, s.z}, {0.07f, 0.025f, 0.1f}, 0.012f, 2);
            b.roundedBox({x, s.y - 0.2f, s.z}, {0.07f, 0.025f, 0.1f}, 0.012f, 2);
            b.set(Emissive, V3{1.0f, 0.6f, 0.3f} * 0.55f);
            b.roundedBox({x, s.y, s.z}, {0.055f, 0.18f, 0.085f}, 0.03f, 3);
        }
        for (int k = 0; k < kSconces; k++) {  // surround speakers, between the sconces
            float z = kSconceZ0 + (static_cast<float>(k) + 0.5f) * kSconceStep;
            if (z > kBackWall - 0.5f) continue;
            b.set(Plastic, {0.016f, 0.016f, 0.017f});
            b.roundedBox({wall - side * 0.12f, aisleFloor(floorY, z) + 3.45f, z}, {0.12f, 0.27f, 0.18f}, 0.025f, 2);
        }

        // A door at the front of each side, with an EXIT sign standing out from the wall above it.
        b.set(Plastic, {0.03f, 0.028f, 0.03f});
        float xd = wall - side * 0.025f;
        b.quad({xd, yFront, kDoorZ - 0.6f}, {xd, yFront, kDoorZ + 0.6f}, {xd, yFront + 2.2f, kDoorZ + 0.6f},
               {xd, yFront + 2.2f, kDoorZ - 0.6f}, inward, 0.7f);
        b.set(Metal, {0.18f, 0.18f, 0.19f});
        for (float dz : {-0.63f, 0.63f}) b.box({wall - side * 0.03f, yFront + 1.13f, kDoorZ + dz}, {0.03f, 1.13f, 0.03f});
        b.box({wall - side * 0.03f, yFront + 2.23f, kDoorZ}, {0.03f, 0.03f, 0.66f});
        b.box({wall - side * 0.07f, yFront + 1.0f, kDoorZ}, {0.02f, 0.02f, 0.45f});  // push bar
        b.box({wall - side * 0.02f, yFront + 2.55f, kDoorZ}, {0.02f, 0.04f, 0.02f});  // the sign's bracket
        b.set(Plastic, kBlackPlastic);
        V3 sign{wall - side * 0.33f, yFront + 2.55f, kDoorZ};
        b.box(sign, {0.3f, 0.11f, 0.035f});
        b.set(Exit, {0, 0, 0});
        float zf = sign.z + 0.036f;
        b.mappedQuad({sign.x - 0.29f, sign.y - 0.1f, zf}, {sign.x + 0.29f, sign.y - 0.1f, zf},
                     {sign.x + 0.29f, sign.y + 0.1f, zf}, {sign.x - 0.29f, sign.y + 0.1f, zf}, {0, 0, 1});
    }
}

void build(Builder& b, float floorY, const std::vector<V3>& sconces) {
    // Nearest rows first, then the big surfaces they hide parts of, so the depth test skips the most shading.
    std::vector<int> rows;
    for (int r = kFirstRow; r <= kLastRow; r++) rows.push_back(r);
    std::stable_sort(rows.begin(), rows.end(), [](int a, int c) { return std::abs(a) < std::abs(c); });
    for (int r : rows) seatRow(b, floorY, r);
    floors(b, floorY);
    fixtures(b, floorY, sconces);
    drapes(b, floorY);
    walls(b, floorY);
}

// ---------------------------------------------------------------------------------------------------------
// Shaders

const char* kVertex = R"(
layout(location = 0) in vec3 position;
layout(location = 1) in vec3 normal;
layout(location = 2) in vec3 color;
layout(location = 3) in vec2 materialOcclusion;
uniform mat4 mvp;
out vec3 vPosition;
out vec3 vNormal;
out vec3 vColor;
out float vOcclusion;
flat out int vMaterial;
void main() {
    vPosition = position;
    vNormal = normal;
    vColor = color;
    vOcclusion = materialOcclusion.y;
    vMaterial = int(materialOcclusion.x + 0.5);
    gl_Position = mvp * vec4(position, 1.0);
})";

// Lighting is in linear light, in units of the display's white; the eye images encode it to sRGB.
const char* kFragment = R"(
in vec3 vPosition;
in vec3 vNormal;
in vec3 vColor;
in float vOcclusion;
flat in int vMaterial;

uniform vec3 eye;
uniform vec3 screenCenter;
uniform vec3 screenRight;
uniform vec3 screenUp;
uniform float screenRadiance;
uniform vec2 matte;
uniform float exposure;
uniform vec3 sconces[SCONCES];

out vec4 fragColor;

const int M_CARPET = 0, M_FABRIC = 1, M_PLASTIC = 2, M_WALL = 3, M_WOOD = 4, M_MASKING = 5, M_CURTAIN = 6,
          M_CEILING = 7, M_EMISSIVE = 8, M_EXIT = 9, M_BOOTH = 10, M_STAGE = 11, M_METAL = 12;
const float PI = 3.14159265;
const vec3 SCREEN_TINT = vec3(0.88, 0.94, 1.0);
const vec3 SCONCE_COLOR = vec3(1.0, 0.6, 0.3);
const vec3 LED_COLOR = vec3(1.0, 0.5, 0.16);
const vec3 COVE_COLOR = vec3(1.0, 0.68, 0.42);
const vec3 WASH_COLOR = vec3(1.0, 0.72, 0.5);
const float SCONCE_POWER = 0.35;
const float LED_POWER = 0.015;
const float COVE_POWER = 0.05;
const float WASH_POWER = 1.2;

float hash(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x), u.y);
}

// Noise that settles to its average once its grain gets near a pixel, instead of shimmering.
float detail(vec2 p) {
    vec2 w = fwidth(p);
    return mix(0.5, noise(p), 1.0 - smoothstep(0.3, 0.8, max(w.x, w.y)));
}

float rowFloor(float r) { return FLOOR_Y + clamp(r, FIRST_ROW - 1.0, LAST_ROW) * RISER; }
float rowOf(float z) { return floor((z - ROW_Z0) / ROW_DEPTH + 0.5); }
float stepOf(float z) { return floor((z - ROW_Z0) / (0.5 * ROW_DEPTH) + 1.0); }  // aisle steps: two a row
float stepFloor(float s) {
    float r = floor(s * 0.5);
    if (r < FIRST_ROW) return rowFloor(FIRST_ROW - 1.0);
    if (r > LAST_ROW) return rowFloor(LAST_ROW);
    return rowFloor(r) - (mod(s, 2.0) < 0.5 ? 0.5 * RISER : 0.0);
}

// Light from a uniformly glowing rectangle onto a matte surface: the polygon's exact form factor
// (edge integrals, as in Heitz et al.'s linearly transformed cosines).
vec3 edge(vec3 a, vec3 b) {
    float x = dot(a, b);
    float y = abs(x);
    float v = (0.8543985 + (0.4965155 + 0.0145206 * y) * y) / (3.4175940 + (4.1616724 + y) * y);
    float thetaOverSine = x > 0.0 ? v : 0.5 * inversesqrt(max(1.0 - x * x, 1e-7)) - v;
    return cross(a, b) * thetaOverSine;
}

float screenFormFactor(vec3 p, vec3 n) {
    vec3 a = normalize(screenCenter - screenRight - screenUp - p);
    vec3 b = normalize(screenCenter + screenRight - screenUp - p);
    vec3 c = normalize(screenCenter + screenRight + screenUp - p);
    vec3 d = normalize(screenCenter - screenRight + screenUp - p);
    vec3 f = edge(a, b) + edge(b, c) + edge(c, d) + edge(d, a);
    return max(-dot(f, n), 0.0) / (2.0 * PI);
}

// How much of the screen the seat backs of the row ahead leave in view (1 in the aisles and up front).
float rowShadow(vec3 p) {
    float inside = 1.0 - smoothstep(BLOCK_HALF - 0.1, BLOCK_HALF + 0.25, abs(p.x));
    float k = floor((p.z - 0.05 - ROW_Z0 - 0.36) / ROW_DEPTH);
    if (inside <= 0.0 || k < FIRST_ROW) return 1.0;
    k = min(k, LAST_ROW);
    float zTop = ROW_Z0 + k * ROW_DEPTH + 0.36;
    float occluder = (rowFloor(k) + 1.18 - p.y) / max(p.z - zTop, 0.02);
    float distance = max(p.z - screenCenter.z, 0.5);
    float halfHeight = abs(screenUp.y);
    float top = (screenCenter.y + halfHeight - p.y) / distance;
    float bottom = (screenCenter.y - halfHeight - p.y) / distance;
    float visible = clamp((top - occluder) / max(top - bottom, 1e-3), 0.0, 1.0);
    return mix(1.0, visible, inside);
}

// Soft, darker floor where it runs under the seats, meets a riser or meets a wall.
float floorOcclusion(vec3 p) {
    float ax = abs(p.x);
    float occlusion = mix(0.5, 1.0, smoothstep(0.0, 0.6, HALF_WIDTH - ax));
    occlusion *= mix(0.6, 1.0, smoothstep(0.0, 0.35, p.z - STAGE_FRONT));
    float r = rowOf(p.z);
    if (ax < BLOCK_HALF + 0.1 && r >= FIRST_ROW && r <= LAST_ROW) {
        float local = p.z - (ROW_Z0 + r * ROW_DEPTH);
        float under = smoothstep(-0.42, -0.22, local) * (1.0 - smoothstep(0.4, 0.55, local));
        occlusion *= 1.0 - 0.65 * under * (1.0 - smoothstep(BLOCK_HALF - 0.25, BLOCK_HALF + 0.05, ax));
        occlusion *= mix(0.55, 1.0, smoothstep(0.0, 0.2, 0.5 * ROW_DEPTH - local));
    } else if (ax > BLOCK_HALF) {
        float toRiser = (1.0 - fract((p.z - ROW_Z0) / (0.5 * ROW_DEPTH))) * 0.5 * ROW_DEPTH;
        occlusion *= mix(0.6, 1.0, smoothstep(0.0, 0.12, toRiser));
    }
    return occlusion;
}

float blinn(vec3 n, vec3 v, vec3 l, float gloss) {
    vec3 h = normalize(v + l);
    return pow(max(dot(n, h), 0.0), gloss) * (gloss + 8.0) / 8.0;
}

// Wall sconces: most of their light goes straight up and down the wall in two soft cones (the scallops).
vec3 sconceLight(vec3 p, vec3 n, vec3 v, float gloss, inout vec3 specular) {
    float total = 0.0;
    int k = int(clamp(floor((p.z - SCONCE_Z0) / SCONCE_STEP), 0.0, float(SCONCES - 2)));
    for (int side = 0; side < 2; side++) {
        for (int j = 0; j < 2; j++) {
            vec3 position = sconces[k + j];
            if (side == 0) position.x = -position.x;
            vec3 d = p - position;
            float distance2 = dot(d, d);
            vec3 l = -d * inversesqrt(distance2);
            float beam = smoothstep(0.7, 0.94, abs(l.y)) * (d.y > 0.0 ? 1.0 : 0.6) + 0.035;
            float e = SCONCE_POWER * beam * max(dot(n, l), 0.0) / (distance2 + 0.03);
            total += e;
            if (gloss > 0.0) specular += SCONCE_COLOR * (e * blinn(n, v, l, gloss));
        }
    }
    return total * SCONCE_COLOR;
}

// The amber strips under each aisle step's nose shine forward and down onto the steps below.
vec3 stepLight(vec3 p, vec3 n) {
    float ax = abs(p.x);
    if (ax < BLOCK_HALF - 0.8) return vec3(0.0);
    float s = stepOf(p.z);
    float total = 0.0;
    for (int j = 1; j <= 2; j++) {
        float e = s + float(j);
        float r = floor(e * 0.5);
        if (r < FIRST_ROW || r > LAST_ROW) continue;
        vec3 position = vec3(sign(p.x) * clamp(ax, BLOCK_HALF + 0.1, HALF_WIDTH - 0.1), stepFloor(e) - 0.025,
                             ROW_Z0 + (e - 1.0) * 0.5 * ROW_DEPTH - 0.01);
        vec3 d = position - p;
        float distance2 = dot(d, d);
        vec3 l = d * inversesqrt(distance2);
        float aim = max(dot(-l, vec3(0.0, -0.45, -0.89)), 0.0);
        total += LED_POWER * aim * max(dot(n, l), 0.0) / (distance2 + 0.004);
    }
    return total * LED_COLOR;
}

// A warm cove light hidden on the ledge along the top of each side wall, glowing across the ceiling.
vec3 coveLight(vec3 p, vec3 n) {
    float total = 0.0;
    for (int side = 0; side < 2; side++) {
        vec3 d = vec3((side == 0 ? -1.0 : 1.0) * (HALF_WIDTH - 0.16) - p.x, Y_CEILING - 0.33 - p.y, 0.0);
        float distance = length(d);
        vec3 l = d / max(distance, 1e-3);
        total += COVE_POWER * smoothstep(-0.02, 0.2, -d.y) * max(dot(n, l), 0.0) / (distance + 0.3);
    }
    return total * COVE_COLOR;
}

// Footlights at the edge of the stage, washing the curtains upwards.
vec3 washLight(vec3 p, vec3 n) {
    float total = 0.0;
    for (int side = 0; side < 2; side++) {
        vec3 d = p - vec3((side == 0 ? -1.0 : 1.0) * 7.65, STAGE_TOP + 0.1, STAGE_FRONT);
        float distance2 = dot(d, d);
        vec3 l = -d * inversesqrt(distance2);
        total += WASH_POWER * smoothstep(0.35, 0.9, -l.y) * max(dot(n, l), 0.0) / (distance2 + 0.3);
    }
    return total * WASH_COLOR;
}

vec3 ambient(vec3 n) {
    return mix(vec3(0.0030, 0.0024, 0.0022), vec3(0.0040, 0.0040, 0.0050), n.y * 0.5 + 0.5)
         + SCREEN_TINT * (screenRadiance * 0.015);
}

// The screen seen in a glossy surface: where the reflected view ray lands on the screen's plane, softened by
// how wide the surface's highlight is.
vec3 screenReflection(vec3 p, vec3 n, vec3 v, float lobe) {
    vec3 r = reflect(-v, n);
    vec3 normal = normalize(cross(screenRight, screenUp));
    float along = dot(r, normal);
    if (along > -0.02) return vec3(0.0);
    float t = dot(screenCenter - p, normal) / along;
    if (t <= 0.0) return vec3(0.0);
    vec3 hit = p + r * t - screenCenter;
    float halfWidth = length(screenRight), halfHeight = length(screenUp);
    vec2 outside = max(abs(vec2(dot(hit, screenRight) / halfWidth, dot(hit, screenUp) / halfHeight))
                       - vec2(halfWidth, halfHeight), 0.0);
    float blur = t * lobe + 0.05;
    return SCREEN_TINT * (screenRadiance * exp(-dot(outside, outside) / (blur * blur)));
}

float box(vec2 p, vec2 size) {
    vec2 d = abs(p) - size;
    return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
}

float segment(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a, ba = b - a;
    return length(pa - ba * clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0));
}

// Distance to the letters EXIT on a sign face (uv 0–1, the face 2.73 times wider than high).
float exitText(vec2 uv) {
    vec2 p = (uv - 0.5) * vec2(2.73, 1.0);
    const float h = 0.3, t = 0.05, w = 0.2;
    vec2 q = p - vec2(-0.635, 0.0);
    float d = box(q - vec2(t - w, 0.0), vec2(t, h));
    d = min(d, box(q - vec2(0.0, h - t), vec2(w, t)));
    d = min(d, box(q - vec2(-0.02, 0.0), vec2(w - 0.02, t)));
    d = min(d, box(q - vec2(0.0, t - h), vec2(w, t)));
    q = p - vec2(-0.115, 0.0);
    d = min(d, segment(q, vec2(t - w, t - h), vec2(w - t, h - t)) - t);
    d = min(d, segment(q, vec2(t - w, h - t), vec2(w - t, t - h)) - t);
    d = min(d, box(p - vec2(0.26, 0.0), vec2(t, h)));
    q = p - vec2(0.635, 0.0);
    d = min(d, box(q - vec2(0.0, h - t), vec2(w, t)));
    d = min(d, box(q, vec2(t, h)));
    return d;
}

vec4 finish(vec3 color, vec3 p) {
    float haze = 1.0 - exp(-length(eye - p) * 0.008);  // a little air between you and the far wall
    color = mix(color, SCREEN_TINT * (0.0015 + screenRadiance * 0.012), haze);
    color *= exposure;
    vec3 over = max(color - 0.6, 0.0);  // a soft shoulder instead of clipping
    color = min(color, vec3(0.6)) + 0.4 * (1.0 - exp(-over / 0.4));
    // Dither by about one output step, so the dark gradients this room is made of don't band.
    float noise = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
#if SRGB_TARGET
    vec3 stepSize = max(2.2 * pow(color, vec3(0.545)), vec3(0.0774)) / 255.0;
    color = max(color + (noise - 0.5) * stepSize, 0.0);
#else
    color = pow(color, vec3(1.0 / 2.2)) + (noise - 0.5) / 255.0;
#endif
    return vec4(color, 1.0);
}

void main() {
    vec3 p = vPosition;
    vec3 n = normalize(vNormal);
    vec3 v = normalize(eye - p);
    int m = vMaterial;

    if (m == M_EMISSIVE) {
        fragColor = finish(vColor, p);
        return;
    }
    if (m == M_EXIT) {
        float d = exitText(vColor.rg);
        float w = fwidth(d) + 1e-4;
        fragColor = finish(vec3(0.12, 1.0, 0.4) * (0.06 + 1.3 * (1.0 - smoothstep(-w, w, d))), p);
        return;
    }
    if (m == M_BOOTH) {  // the projection booth: a dim room behind glass, and the lens while a film plays
        vec2 uv = vColor.rg;
        vec3 c = vec3(0.010, 0.012, 0.018) * (0.6 + 0.8 * uv.y);
        float lens = vColor.b * (screenRadiance > 0.0 ? 1.0 : 0.12);
        float r = length((uv - vec2(0.5, 0.42)) * vec2(1.7, 1.0));
        float w = fwidth(r) + 1e-4;
        c += lens * (vec3(1.0, 0.96, 0.88) * 1.6 * (1.0 - smoothstep(0.07 - w, 0.07 + w, r))
                     + vec3(0.35, 0.38, 0.45) * 0.25 * exp(-r * 9.0));
        fragColor = finish(c, p);
        return;
    }

    vec3 albedo = vColor;
    float occlusion = vOcclusion;
    vec3 emission = vec3(0.0);
    float gloss = 0.0;
    vec3 specularColor = vec3(0.04);
    float velvet = 0.0;

    if (m == M_CARPET) {  // a dark carpet with a gold diamond lattice
        vec2 c = abs(n.y) > 0.5 ? p.xz : (abs(n.z) > 0.5 ? p.xy : p.zy);
        vec2 q = c * 2.0;
        float a = abs(fract(q.x + q.y) - 0.5), b = abs(fract(q.x - q.y) - 0.5);
        float w = fwidth(q.x + q.y) + 1e-4;
        float lines = 1.0 - smoothstep(0.035, 0.035 + 1.5 * w, min(a, b));
        float dots = 1.0 - smoothstep(0.08, 0.08 + 1.5 * w, length(vec2(0.5 - a, 0.5 - b)));
        float motif = mix(0.12, max(lines, dots), 1.0 - smoothstep(0.1, 0.3, w));
        albedo = mix(albedo, vec3(0.15, 0.095, 0.04), motif * 0.75) * (0.85 + 0.3 * detail(c * 45.0));
        if (n.y > 0.5) occlusion *= floorOcclusion(p);
    } else if (m == M_FABRIC) {  // velvet; seat backs have three stitched channels
        velvet = 1.4;
        if (p.y - rowFloor(rowOf(p.z)) > 0.6) {
            float local = p.x - floor(p.x / SEAT_PITCH + 0.5) * SEAT_PITCH;
            float w = fwidth(local) + 1e-4;
            float seam = smoothstep(0.005, 0.005 + 1.5 * w, abs(abs(local) - 0.085));
            albedo *= mix(0.5, 1.0, seam);
            occlusion *= mix(0.75, 1.0, seam);
        }
    } else if (m == M_PLASTIC) {
        gloss = 40.0;
        specularColor = vec3(0.045);
    } else if (m == M_WALL) {  // fabric acoustic panels, each a slightly different shade, with shadowed seams
        vec2 wall = vec2(abs(n.x) > 0.5 ? p.z : p.x, p.y);
        vec2 size = vec2(1.8, 2.2);
        vec2 cell = (wall - vec2(0.0, 0.35)) / size;
        vec2 toSeam = (0.5 - abs(fract(cell) - 0.5)) * size;
        float seam = min(toSeam.x, toSeam.y);
        float groove = smoothstep(0.008, 0.008 + 1.5 * fwidth(seam) + 1e-4, seam);
        albedo *= (0.9 + 0.2 * hash(floor(cell))) * mix(0.35, 1.0, groove) * (0.88 + 0.24 * detail(wall * 90.0));
        occlusion *= (0.85 + 0.15 * smoothstep(0.0, 0.12, seam)) * mix(0.7, 1.0, smoothstep(0.0, 0.8, Y_CEILING - p.y));
    } else if (m == M_WOOD || m == M_STAGE) {
        vec2 g = abs(n.x) > 0.5 ? p.zy : (abs(n.z) > 0.5 ? p.xy : p.xz);
        float grain = detail(vec2(g.x * 2.5, g.y * 70.0)) * 0.6 + detail(vec2(g.x * 9.0, g.y * 190.0)) * 0.4;
        albedo *= 0.65 + 0.7 * grain;
        gloss = m == M_WOOD ? 36.0 : 14.0;
        if (m == M_WOOD && abs(n.x) > 0.5 && abs(p.x) > HALF_WIDTH - 0.05) {  // wainscot boards
            float s = (0.5 - abs(fract(p.z / 0.9) - 0.5)) * 0.9;
            albedo *= mix(0.45, 1.0, smoothstep(0.003, 0.003 + 1.5 * fwidth(s) + 1e-4, s));
        }
    } else if (m == M_MASKING) {  // black masking, and the white screen wherever no picture covers it
        vec2 q = abs(vec2(p.x, p.y - SCREEN_CENTER_Y)) - matte;
        float e = max(q.x, q.y);
        float w = fwidth(e) + 1e-4;
        float screen = 1.0 - smoothstep(-w, w, e);
        albedo = mix(albedo, vec3(0.6), screen);
        velvet = 0.5 * (1.0 - screen);
        emission += screen * vec3(0.022, 0.02, 0.018);
    } else if (m == M_CURTAIN) {
        velvet = 2.0;
    } else if (m == M_CEILING) {  // fibre-optic stars
        vec2 cell = p.xz * 2.4;
        vec2 id = floor(cell);
        float h = hash(id);
        if (h > 0.62) {
            vec2 center = id + 0.5 + (vec2(hash(id + 17.0), hash(id + 31.0)) - 0.5) * 0.7;
            float pixel = max(fwidth(cell.x), fwidth(cell.y));
            float radius = max(0.025, pixel * 0.9);
            float energy = 0.025 * 0.025 / (radius * radius);  // smaller than a pixel: dimmer, not shimmering
            float star = (1.0 - smoothstep(0.0, radius, length(cell - center))) * energy * (h - 0.62) / 0.38;
            emission += vec3(0.8, 0.88, 1.0) * star * 0.9;
        }
    } else if (m == M_METAL) {
        gloss = 28.0;
        specularColor = albedo;
        albedo *= 0.15;
    }

    vec3 specular = vec3(0.0);
    vec3 light = ambient(n);
    if (screenRadiance > 0.0) {
        float inFront = step(0.0, dot(p - screenCenter, cross(screenRight, screenUp)));
        light += SCREEN_TINT * (screenRadiance * screenFormFactor(p, n) * rowShadow(p) * inFront);
    }
    light += sconceLight(p, n, v, gloss, specular);
    light += stepLight(p, n);
    light += coveLight(p, n);
    if (p.z < FRONT_WALL + 4.0) light += washLight(p, n);

    float facing = max(dot(n, v), 0.0);
    vec3 color = albedo * light * occlusion;
    if (velvet > 0.0) color *= 0.75 + velvet * pow(1.0 - facing, 3.0);  // velvet brightens at grazing angles
    if (gloss > 0.0) {
        vec3 fresnel = specularColor + (1.0 - specularColor) * pow(1.0 - facing, 5.0);
        vec3 reflection = specular;
        if (screenRadiance > 0.0) reflection += screenReflection(p, n, v, sqrt(2.0 / gloss));
        color += fresnel * reflection * occlusion;
    }
    fragColor = finish(color + emission, p);
})";

std::string header(float floorY, bool srgbTarget) {
    char text[1024];
    snprintf(text, sizeof(text),
             "#version 300 es\n"
             "precision highp float;\n"
             "precision highp int;\n"
             "#define FLOOR_Y (%.4f)\n#define ROW_DEPTH (%.4f)\n#define RISER (%.4f)\n#define ROW_Z0 (%.4f)\n"
             "#define FIRST_ROW (%.1f)\n#define LAST_ROW (%.1f)\n#define BLOCK_HALF (%.4f)\n#define HALF_WIDTH (%.4f)\n"
             "#define FRONT_WALL (%.4f)\n#define Y_CEILING (%.4f)\n#define STAGE_FRONT (%.4f)\n#define STAGE_TOP (%.4f)\n"
             "#define SEAT_PITCH (%.4f)\n#define SCREEN_CENTER_Y (%.4f)\n"
             "#define SCONCES %d\n#define SCONCE_Z0 (%.4f)\n#define SCONCE_STEP (%.4f)\n#define SRGB_TARGET %d\n",
             floorY, kRowDepth, kRiser, kRowZ0, static_cast<float>(kFirstRow), static_cast<float>(kLastRow), kBlockHalf,
             kHalfWidth, kFrontWall, kCeiling, kStageFront, rowFloor(floorY, kFirstRow - 1) + kStageHeight, kSeatPitch,
             Cinema::kScreenCenterY, kSconces, kSconceZ0, kSconceStep, srgbTarget ? 1 : 0);
    return text;
}

GLuint compile(GLenum type, const std::string& source) {
    GLuint shader = glCreateShader(type);
    const char* text = source.c_str();
    glShaderSource(shader, 1, &text, nullptr);
    glCompileShader(shader);
    GLint ok = 0;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        char log[4096];
        glGetShaderInfoLog(shader, sizeof(log), nullptr, log);
        LOGE("Cinema shader didn't compile: %s", log);
        glDeleteShader(shader);
        return 0;
    }
    return shader;
}

}  // namespace

bool Cinema::init(float floorY, bool srgbTarget) {
    while (glGetError() != GL_NO_ERROR) {
    }
    std::string common = header(floorY, srgbTarget);
    GLuint vertex = compile(GL_VERTEX_SHADER, common + kVertex);
    GLuint fragment = compile(GL_FRAGMENT_SHADER, common + kFragment);
    if (!vertex || !fragment) return false;
    program_ = glCreateProgram();
    glAttachShader(program_, vertex);
    glAttachShader(program_, fragment);
    glLinkProgram(program_);
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    GLint ok = 0;
    glGetProgramiv(program_, GL_LINK_STATUS, &ok);
    if (!ok) {
        char log[4096];
        glGetProgramInfoLog(program_, sizeof(log), nullptr, log);
        LOGE("Cinema shader didn't link: %s", log);
        return false;
    }
    mvp_ = glGetUniformLocation(program_, "mvp");
    eye_ = glGetUniformLocation(program_, "eye");
    screenCenter_ = glGetUniformLocation(program_, "screenCenter");
    screenRight_ = glGetUniformLocation(program_, "screenRight");
    screenUp_ = glGetUniformLocation(program_, "screenUp");
    screenRadiance_ = glGetUniformLocation(program_, "screenRadiance");
    matte_ = glGetUniformLocation(program_, "matte");
    exposure_ = glGetUniformLocation(program_, "exposure");

    std::vector<V3> sconces = sconcePositions(floorY);
    std::vector<float> packed;
    for (V3 s : sconces) packed.insert(packed.end(), {s.x, s.y, s.z});
    glUseProgram(program_);
    glUniform3fv(glGetUniformLocation(program_, "sconces"), kSconces, packed.data());

    Builder b;
    build(b, floorY, sconces);
    indexCount_ = static_cast<GLsizei>(b.indices.size());

    GLint previous = 0;
    glGetIntegerv(GL_VERTEX_ARRAY_BINDING, &previous);
    glGenVertexArrays(1, &vertexArray_);
    glBindVertexArray(vertexArray_);
    glGenBuffers(1, &vertexBuffer_);
    glBindBuffer(GL_ARRAY_BUFFER, vertexBuffer_);
    glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(b.vertices.size() * sizeof(Vertex)), b.vertices.data(),
                 GL_STATIC_DRAW);
    glGenBuffers(1, &indexBuffer_);
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, indexBuffer_);
    glBufferData(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLsizeiptr>(b.indices.size() * sizeof(uint32_t)), b.indices.data(),
                 GL_STATIC_DRAW);
    const auto stride = static_cast<GLsizei>(sizeof(Vertex));
    auto attribute = [&](GLuint location, GLint size, size_t offset) {
        glEnableVertexAttribArray(location);
        glVertexAttribPointer(location, size, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(offset));
    };
    attribute(0, 3, offsetof(Vertex, position));
    attribute(1, 3, offsetof(Vertex, normal));
    attribute(2, 3, offsetof(Vertex, color));
    attribute(3, 2, offsetof(Vertex, material));
    glBindVertexArray(static_cast<GLuint>(previous));

    GLenum error = glGetError();
    LOGI("Cinema built: %zu vertices, %d triangles (GL error %d)", b.vertices.size(), indexCount_ / 3, error);
    return error == GL_NO_ERROR;
}

void Cinema::draw(const M4& viewProjection, const M4& model, const CinemaFrame& f) {
    GLint previous = 0;
    glGetIntegerv(GL_VERTEX_ARRAY_BINDING, &previous);
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LEQUAL);
    glDepthMask(GL_TRUE);
    glEnable(GL_CULL_FACE);
    glCullFace(GL_BACK);
    glFrontFace(GL_CCW);
    glDisable(GL_BLEND);

    glUseProgram(program_);
    M4 mvp = mul(viewProjection, model);
    glUniformMatrix4fv(mvp_, 1, GL_FALSE, mvp.m);
    glUniform3f(eye_, f.eye.x, f.eye.y, f.eye.z);
    glUniform3f(screenCenter_, f.screenCenter.x, f.screenCenter.y, f.screenCenter.z);
    glUniform3f(screenRight_, f.screenRight.x, f.screenRight.y, f.screenRight.z);
    glUniform3f(screenUp_, f.screenUp.x, f.screenUp.y, f.screenUp.z);
    glUniform1f(screenRadiance_, f.screenRadiance);
    glUniform2f(matte_, f.matteHalfWidth, f.matteHalfHeight);
    glUniform1f(exposure_, f.exposure);
    glBindVertexArray(vertexArray_);
    glDrawElements(GL_TRIANGLES, indexCount_, GL_UNSIGNED_INT, nullptr);

    glBindVertexArray(static_cast<GLuint>(previous));
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_CULL_FACE);
    glEnable(GL_BLEND);
}
