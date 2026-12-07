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

# R01 neutral CPU backend and owner execution, independent of codec math.
add_subdirectory(../backends/cpu ${CMAKE_CURRENT_BINARY_DIR}/cpu)
add_library(hetero_cpu_runtime STATIC src/cpu_runtime.cpp src/host_pool.cpp)
target_include_directories(hetero_cpu_runtime PUBLIC include)
target_compile_features(hetero_cpu_runtime PUBLIC cxx_std_20)
target_link_libraries(hetero_cpu_runtime PUBLIC hetero_cpu_provider hetero_contracts)
target_compile_options(hetero_cpu_runtime PRIVATE -Wall -Wextra -Wpedantic)
set_target_properties(hetero_cpu_runtime PROPERTIES POSITION_INDEPENDENT_CODE ON)
add_subdirectory(../codec-av1/algorithms/cpu ${CMAKE_CURRENT_BINARY_DIR}/av1_cpu)
add_executable(hetero_cpu_runtime_contract ../../tests/runtime/cpu_runtime_contract.cpp)
target_link_libraries(hetero_cpu_runtime_contract PRIVATE hetero_cpu_runtime)
add_test(NAME hetero_cpu_runtime_contract COMMAND hetero_cpu_runtime_contract)
set_tests_properties(hetero_cpu_runtime_contract PROPERTIES TIMEOUT 15)
add_executable(hetero_cpu_runtime_real ../../tests/runtime/cpu_runtime_real.cpp)
target_link_libraries(hetero_cpu_runtime_real PRIVATE hetero_cpu_runtime gav1_cpu_score_adapter)
add_executable(hetero_cpu_retained_contract ../../tests/runtime/cpu_retained_contract.cpp)
target_link_libraries(hetero_cpu_retained_contract PRIVATE hetero_cpu_runtime)
add_test(NAME hetero_cpu_retained_contract COMMAND hetero_cpu_retained_contract)
set_tests_properties(hetero_cpu_retained_contract PROPERTIES TIMEOUT 15)
add_executable(hetero_cpu_retained_real ../../tests/runtime/cpu_retained_real.cpp)
target_link_libraries(hetero_cpu_retained_real PRIVATE hetero_cpu_runtime gav1_cpu_score_adapter)
