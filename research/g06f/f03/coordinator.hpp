#pragma once
#include <stdexcept>
#include <string>

// The same coordinator is used by native one-shot and persistent paths.
// A failed close must stop dispatch and prevent publication.
template<class RunGroup, class Publish>
void run_and_publish(unsigned groups, RunGroup run_group, Publish publish) {
    for (unsigned group = 0; group < groups; ++group) {
        const auto closed = run_group(group);
        if (closed.cleanup_errors || closed.quarantined)
            throw std::runtime_error("cleanup failure: " + closed.first_cleanup_error +
                                     "; errors=" + std::to_string(closed.cleanup_errors) +
                                     "; quarantined=" + std::to_string(closed.quarantined));
    }
    publish();
}
