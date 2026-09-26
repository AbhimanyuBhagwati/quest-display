// Small vector / quaternion / matrix helpers for the theater. Matrices are column-major (OpenGL order).
#pragma once

#include <openxr/openxr.h>

#include <algorithm>
#include <cmath>

struct V3 {
    float x = 0, y = 0, z = 0;
};

inline V3 v3(float x, float y, float z) { return {x, y, z}; }
inline V3 operator+(V3 a, V3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V3 operator-(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V3 operator*(V3 a, float s) { return {a.x * s, a.y * s, a.z * s}; }
inline float dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V3 cross(V3 a, V3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline float length(V3 a) { return std::sqrt(dot(a, a)); }
inline V3 normalize(V3 a) {
    float l = length(a);
    return l > 1e-6f ? a * (1.0f / l) : V3{0, 0, -1};
}
inline V3 fromXr(XrVector3f v) { return {v.x, v.y, v.z}; }
inline XrVector3f toXr(V3 v) { return {v.x, v.y, v.z}; }

using Quat = XrQuaternionf;  // x, y, z, w

inline Quat qmul(Quat a, Quat b) {
    return {a.w * b.x + a.x * b.w + a.y * b.z - a.z * b.y,
            a.w * b.y - a.x * b.z + a.y * b.w + a.z * b.x,
            a.w * b.z + a.x * b.y - a.y * b.x + a.z * b.w,
            a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z};
}
inline Quat qconj(Quat q) { return {-q.x, -q.y, -q.z, q.w}; }
inline Quat qaxis(V3 axis, float angle) {
    float s = std::sin(angle * 0.5f);
    return {axis.x * s, axis.y * s, axis.z * s, std::cos(angle * 0.5f)};
}
inline V3 rotate(Quat q, V3 v) {
    V3 u{q.x, q.y, q.z};
    V3 t = cross(u, v) * 2.0f;
    return v + t * q.w + cross(u, t);
}

/// Orientation whose +Z axis points along `normal` (yaw, then pitch; never rolls).
/// Surfaces are visible from +Z, so a screen facing the viewer has normal = viewer - screen.
inline Quat facing(V3 normal) {
    V3 n = normalize(normal);
    float yaw = std::atan2(n.x, n.z);
    float pitch = -std::asin(std::clamp(n.y, -1.0f, 1.0f));
    return qmul(qaxis({0, 1, 0}, yaw), qaxis({1, 0, 0}, pitch));
}

inline XrPosef pose(V3 position, Quat orientation) { return {orientation, toXr(position)}; }

struct M4 {
    float m[16];
};

inline M4 mul(const M4& a, const M4& b) {
    M4 r{};
    for (int c = 0; c < 4; c++)
        for (int row = 0; row < 4; row++) {
            float s = 0;
            for (int k = 0; k < 4; k++) s += a.m[k * 4 + row] * b.m[c * 4 + k];
            r.m[c * 4 + row] = s;
        }
    return r;
}

inline M4 fromPose(const XrPosef& p) {
    const Quat& q = p.orientation;
    float xx = q.x * q.x, yy = q.y * q.y, zz = q.z * q.z;
    float xy = q.x * q.y, xz = q.x * q.z, yz = q.y * q.z;
    float wx = q.w * q.x, wy = q.w * q.y, wz = q.w * q.z;
    return {{1 - 2 * (yy + zz), 2 * (xy + wz), 2 * (xz - wy), 0,
             2 * (xy - wz), 1 - 2 * (xx + zz), 2 * (yz + wx), 0,
             2 * (xz + wy), 2 * (yz - wx), 1 - 2 * (xx + yy), 0,
             p.position.x, p.position.y, p.position.z, 1}};
}

/// Inverse of a rotation + translation matrix.
inline M4 invertRigid(const M4& a) {
    M4 r{};
    for (int i = 0; i < 3; i++)
        for (int j = 0; j < 3; j++) r.m[i * 4 + j] = a.m[j * 4 + i];
    for (int i = 0; i < 3; i++)
        r.m[12 + i] = -(r.m[0 + i] * a.m[12] + r.m[4 + i] * a.m[13] + r.m[8 + i] * a.m[14]);
    r.m[15] = 1;
    return r;
}

/// Asymmetric OpenGL projection from an OpenXR field of view.
inline M4 projection(const XrFovf& fov, float nearZ, float farZ) {
    float l = std::tan(fov.angleLeft), r = std::tan(fov.angleRight);
    float d = std::tan(fov.angleDown), u = std::tan(fov.angleUp);
    M4 p{};
    p.m[0] = 2 / (r - l);
    p.m[5] = 2 / (u - d);
    p.m[8] = (r + l) / (r - l);
    p.m[9] = (u + d) / (u - d);
    p.m[10] = -(farZ + nearZ) / (farZ - nearZ);
    p.m[11] = -1;
    p.m[14] = -(2 * farZ * nearZ) / (farZ - nearZ);
    return p;
}
