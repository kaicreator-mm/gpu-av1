add_library(gav1_r5_mode_batch SHARED mode_batch.cpp)
target_include_directories(gav1_r5_mode_batch PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_features(gav1_r5_mode_batch PUBLIC cxx_std_20)
target_compile_options(gav1_r5_mode_batch PRIVATE -Wall -Wextra -Wpedantic -Werror)
