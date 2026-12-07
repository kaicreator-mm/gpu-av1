# HW-R3 native implementation

Initial P01 data ABI. Build with CMake and a C++20 compiler:

    cmake -S native -B build/native -DCMAKE_BUILD_TYPE=Release
    cmake --build build/native
    ctest --test-dir build/native --output-on-failure

`gav1_data` currently implements owned immutable CPU frame storage for
640x384 and native visible 1920x1080 (bottom padding to 1088), read-only
plane views and canonical sparse 16-position coefficient pack/unpack for
TX16/32/64 in the existing bounded research strategy. The public C ABI
is versioned independently of the implementation. Input is contiguous
8-bit YUV420. A frame owns a copy; view pointers cease to be valid when
the owner is destroyed. Calls require valid caller-owned buffers and
non-aliasing input/output, and no concurrent destroy. No thread-safe
shared ownership, device allocation, full AV1 coefficient coverage,
encoder frame-to-packet implementation or production ABI stability is
claimed yet. C ABI status values report unsupported and invalid inputs
without throwing exceptions across the boundary.

Next P01 work: typed source/reference/candidate IDs, variant and policy
identity, native context grid and bounded arena ownership, encoder C
ABI contract and actual integration smoke without fictitious packet
generation. P02 implements real encoding; P03 implements readiness,
backpressure, events and deterministic commit. Keep Python as the
independent oracle and reuse existing native algorithm implementations.
