# Retain the tested implementation paths until R01 owns runtime migration.
# These sources and their headers have no AV1 math/data dependency.
add_library(hetero_runtime_primitives STATIC
    ../../src/runtime.cpp ../../src/executor.cpp
    ../../src/continuous.cpp ../../src/residency.cpp)
target_include_directories(hetero_runtime_primitives PUBLIC ../../include)
target_compile_features(hetero_runtime_primitives PUBLIC cxx_std_20)
target_compile_options(hetero_runtime_primitives PRIVATE -Wall -Wextra -Wpedantic)
target_link_libraries(hetero_runtime_primitives PUBLIC Threads::Threads)
set_target_properties(hetero_runtime_primitives PROPERTIES POSITION_INDEPENDENT_CODE ON)
