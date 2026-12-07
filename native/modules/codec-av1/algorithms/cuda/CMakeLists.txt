# Compose only after neutral backend and existing gav1_cuda targets.
add_library(gav1_resident_provider STATIC resident_provider.cpp)
target_include_directories(gav1_resident_provider PUBLIC .)
target_link_libraries(gav1_resident_provider PUBLIC hetero_cuda_backend gav1_cuda)
target_compile_features(gav1_resident_provider PUBLIC cxx_std_20)
target_compile_options(gav1_resident_provider PRIVATE -Wall -Wextra -Wpedantic)
