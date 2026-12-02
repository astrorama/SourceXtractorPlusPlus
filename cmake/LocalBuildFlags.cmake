include_guard(GLOBAL)


# Build type compilation flags (if different from default or unknown to CMake)
set(CMAKE_CXX_FLAGS_RELEASE "-O3 -ffast-math"
    CACHE STRING "Flags used by the compiler during release builds."
    FORCE)
set(CMAKE_C_FLAGS_RELEASE "-O3 -ffast-math"
    CACHE STRING "Flags used by the compiler during release builds."
    FORCE)

set(CMAKE_CXX_FLAGS_RELWITHDEBINFO "-O3 -ffast-math -g${DEBUG_FORMAT}${DEBUG_LEVEL}"
    CACHE STRING "Flags used by the compiler during Release with Debug Info builds."
    FORCE)
set(CMAKE_C_FLAGS_RELWITHDEBINFO "-O3 -ffast-math -g${DEBUG_FORMAT}${DEBUG_LEVEL}"
    CACHE STRING "Flags used by the compiler during Release with Debug Info builds."
    FORCE)

# Define ELEMENTS_HIDE_SYMBOLS for the preprocessor only, so the visibility macros in ElementsKernel/Export.h
# (ELEMENTS_API, ELEMENTS_EXPORT, ...) expand to __attribute__((visibility("default"))) instead of nothing.
# Toolchains that add -fvisibility-inlines-hidden to CXXFLAGS, such as conda-forge's, need this: see
# SEFramework/Image/PaddedImage.h.
#
# The ELEMENTS_HIDE_SYMBOLS CMake option would also compile everything with -fvisibility=hidden
# and generate a `<lib>_export.h` header per library so that only symbols marked ELEMENTS_API
# are exported.  This would be good to consider enabling but for the immediate purposes it's
# overkill.
if(NOT ELEMENTS_HIDE_SYMBOLS)
  add_definitions(-DELEMENTS_HIDE_SYMBOLS)
endif()
