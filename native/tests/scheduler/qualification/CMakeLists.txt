cmake_minimum_required(VERSION 3.20)
project(hetero_qualification_consumer LANGUAGES C CXX)
# Reuse current exact E02 composition, without modifying shared or prior paths.
enable_testing()
add_subdirectory(../feedback/future_feedback feedback)
add_executable(hetero_qualification_pressure_real pressure_real.cpp)
target_link_libraries(hetero_qualification_pressure_real PRIVATE hetero_future_feedback hetero_generated_execution hetero_cuda_backend hetero_cpu_provider)
target_compile_options(hetero_qualification_pressure_real PRIVATE -Wall -Wextra -Wpedantic -Werror)
