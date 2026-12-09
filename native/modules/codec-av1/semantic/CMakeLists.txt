if(NOT TARGET hetero_semantic)
  add_subdirectory(../../scheduler/semantic semantic)
endif()
add_library(gav1_inter_semantic STATIC src/inter_semantic.cpp)
target_include_directories(gav1_inter_semantic PUBLIC include)
target_link_libraries(gav1_inter_semantic PUBLIC gav1_key hetero_semantic)
target_compile_options(gav1_inter_semantic PRIVATE -Wall -Wextra -Wpedantic -Werror)

# Additive R5 semantic frontend; existing legacy target unchanged.
add_library(gav1_picture_semantic STATIC src/picture_semantic.cpp)
target_include_directories(gav1_picture_semantic PUBLIC include)
target_link_libraries(gav1_picture_semantic PUBLIC hetero_semantic)
target_compile_features(gav1_picture_semantic PUBLIC cxx_std_20)
target_compile_options(gav1_picture_semantic PRIVATE -Wall -Wextra -Wpedantic -Werror)
