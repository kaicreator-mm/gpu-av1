#pragma once
#include "hetero/host_profile.hpp"
#include <filesystem>
namespace hetero::detail {
// Internal Linux discovery seam: tests exercise the production traversal
// against a controlled filesystem, not a duplicate policy algorithm.
void read_cgroup_limits(HostSnapshot&,const std::filesystem::path& root,
    const std::filesystem::path& membership,const std::filesystem::path& mountinfo,
    bool initial_namespace);
}
