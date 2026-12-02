include_guard(GLOBAL)


# -ffast-math implies -ffinite-math-only, which makes NaN/Inf operations undefined behavior:
# Every isnan/isinf test is then compiled out, and the result of any comparison involving a NaN
# becomes unpredicatable (compiler/arch-dependent). Set this to OFF to keep the rest of
# -ffast-math while restoring IEEE semantics for non-finite values.
option(FINITE_MATH_ONLY "Let -ffast-math assume that no NaN or Inf ever occurs" OFF)

set(FAST_MATH_FLAGS "-ffast-math")
if(NOT FINITE_MATH_ONLY)
  # Must follow -ffast-math, which would otherwise re-enable the assumption
  set(FAST_MATH_FLAGS "${FAST_MATH_FLAGS} -fno-finite-math-only")
endif()


# Build type compilation flags (if different from default or unknown to CMake)
set(CMAKE_CXX_FLAGS_RELEASE "-O3 ${FAST_MATH_FLAGS}"
    CACHE STRING "Flags used by the compiler during release builds."
    FORCE)
set(CMAKE_C_FLAGS_RELEASE "-O3 ${FAST_MATH_FLAGS}"
    CACHE STRING "Flags used by the compiler during release builds."
    FORCE)

set(CMAKE_CXX_FLAGS_RELWITHDEBINFO "-O3 ${FAST_MATH_FLAGS} -g${DEBUG_FORMAT}${DEBUG_LEVEL}"
    CACHE STRING "Flags used by the compiler during Release with Debug Info builds."
    FORCE)
set(CMAKE_C_FLAGS_RELWITHDEBINFO "-O3 ${FAST_MATH_FLAGS} -g${DEBUG_FORMAT}${DEBUG_LEVEL}"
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
