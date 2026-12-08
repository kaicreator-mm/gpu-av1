# Explicit neutral composition; caller owns physical and execution dependencies.
if(NOT TARGET hetero_physical OR NOT TARGET hetero_device_plan)
  message(FATAL_ERROR "future feedback requires physical and device plan targets")
endif()
add_library(hetero_future_feedback STATIC ../src/future_feedback.cpp)
target_include_directories(hetero_future_feedback PUBLIC ../include)
target_link_libraries(hetero_future_feedback PUBLIC hetero_physical hetero_device_plan)
target_compile_features(hetero_future_feedback PUBLIC cxx_std_20)
target_compile_options(hetero_future_feedback PRIVATE -Wall -Wextra -Wpedantic -Werror)
