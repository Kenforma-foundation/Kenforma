cmake_minimum_required(VERSION 3.18)
project(kenforma_native LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(OpenMP)
find_package(Eigen3 QUIET)
find_package(OpenCASCADE QUIET)

set(KF_NATIVE_SOURCES
    src/bvh_broadphase.cpp
)

if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/src/sketch_lm_kernel.cpp")
    list(APPEND KF_NATIVE_SOURCES src/sketch_lm_kernel.cpp)
endif()

if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/src/assembly_mate_kernel.cpp")
    list(APPEND KF_NATIVE_SOURCES src/assembly_mate_kernel.cpp)
endif()

if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/src/mesh_raycast.cpp")
    list(APPEND KF_NATIVE_SOURCES src/mesh_raycast.cpp)
endif()

add_library(kenforma_native SHARED ${KF_NATIVE_SOURCES})

if(MSVC)
    target_compile_options(kenforma_native PRIVATE /O2 /W3 /DNOMINMAX)
else()
    target_compile_options(kenforma_native PRIVATE -O3 -Wall -Wextra -fPIC)
endif()

if(OpenMP_CXX_FOUND)
    target_link_libraries(kenforma_native PRIVATE OpenMP::OpenMP_CXX)
    message(STATUS "Kenforma native: OpenMP enabled")
else()
    message(STATUS "Kenforma native: OpenMP not found (single-threaded build)")
endif()

if(Eigen3_FOUND)
    target_link_libraries(kenforma_native PRIVATE Eigen3::Eigen)
    target_compile_definitions(kenforma_native PRIVATE KENFORMA_USE_EIGEN=1)
    message(STATUS "Kenforma native: Eigen3 detected")
endif()

if(OpenCASCADE_FOUND)
    message(STATUS "Kenforma native: OpenCASCADE detected (${OpenCASCADE_INCLUDE_DIR})")
endif()

set_target_properties(kenforma_native PROPERTIES
    LIBRARY_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
)
