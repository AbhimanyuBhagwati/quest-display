cmake_minimum_required(VERSION 3.22.1)
project(questtheater CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# The OpenXR loader and headers, from the openxr_loader_for_android AAR (prefab).
find_package(OpenXR REQUIRED CONFIG)

add_library(questtheater SHARED theater.cpp renderer.cpp cinema.cpp environment.cpp)
target_compile_options(questtheater PRIVATE -Wall -Wextra -Wno-unused-parameter -Wno-missing-field-initializers)
target_link_libraries(questtheater OpenXR::openxr_loader EGL GLESv3 android jnigraphics log)
