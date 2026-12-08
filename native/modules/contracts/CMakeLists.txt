add_library(hetero_contracts STATIC src/contracts.cpp src/host_profile.cpp)
target_include_directories(hetero_contracts PUBLIC include)
target_compile_features(hetero_contracts PUBLIC cxx_std_20)
target_compile_options(hetero_contracts PRIVATE -Wall -Wextra -Wpedantic)
set_target_properties(hetero_contracts PROPERTIES POSITION_INDEPENDENT_CODE ON)

add_executable(hetero_hardware_profile_contract ../../tests/scheduler/contracts/hardware_profile_contract.cpp)
target_link_libraries(hetero_hardware_profile_contract PRIVATE hetero_contracts)
target_compile_options(hetero_hardware_profile_contract PRIVATE -Wall -Wextra -Wpedantic -Werror)
add_test(NAME hetero_hardware_profile_contract COMMAND hetero_hardware_profile_contract)
set_tests_properties(hetero_hardware_profile_contract PROPERTIES TIMEOUT 10)

add_executable(hetero_graph_declaration_contract ../../tests/scheduler/contracts/graph_declaration_contract.cpp)
target_link_libraries(hetero_graph_declaration_contract PRIVATE hetero_contracts)
target_compile_options(hetero_graph_declaration_contract PRIVATE -Wall -Wextra -Wpedantic -Werror)
add_test(NAME hetero_graph_declaration_contract COMMAND hetero_graph_declaration_contract)
set_tests_properties(hetero_graph_declaration_contract PROPERTIES TIMEOUT 10)

# Cross-layer test consumer only. Defer to the end of the top-level
# composition: native adds contracts before defining hetero_cpu_graph.
# Standalone contracts consumers must not require scheduler/execution.
function(hetero_register_graph_provider_seam_test)
  if(TARGET hetero_cpu_graph)
    add_executable(hetero_graph_provider_seam_real
      "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../../tests/scheduler/contracts/graph_provider_seam_real.cpp")
    target_link_libraries(hetero_graph_provider_seam_real PRIVATE hetero_cpu_graph)
    target_compile_options(hetero_graph_provider_seam_real PRIVATE -Wall -Wextra -Wpedantic -Werror)
    add_test(NAME hetero_graph_provider_seam_real COMMAND hetero_graph_provider_seam_real)
    set_tests_properties(hetero_graph_provider_seam_real PROPERTIES TIMEOUT 20)
  endif()
endfunction()
cmake_language(DEFER DIRECTORY "${CMAKE_SOURCE_DIR}" CALL hetero_register_graph_provider_seam_test)
