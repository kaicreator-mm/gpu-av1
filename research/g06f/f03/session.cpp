// G06-F F03: persistent codec-owned CUDA session for the accepted E01 inverse kernel.
#include <cuda.h>
#include "coordinator.hpp"
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace {
constexpr unsigned kInputInts = 5123;
constexpr unsigned kOutputInts = 9218;
constexpr unsigned kThreads = 64;
constexpr unsigned kMaxBlocks = 128;
constexpr std::uint64_t kDeviceCap = 128ull * 1024 * 1024;
constexpr std::uint64_t kPinnedCap = 128ull * 1024 * 1024;

using Clock = std::chrono::steady_clock;
double elapsed_ms(Clock::time_point start, Clock::time_point end) {
    return std::chrono::duration<double, std::milli>(end - start).count();
}

std::string cuda_error(CUresult result, const char* operation) {
    const char* name = nullptr;
    const char* message = nullptr;
    cuGetErrorName(result, &name);
    cuGetErrorString(result, &message);
    std::ostringstream out;
    out << operation << " failed: " << (name ? name : "CUDA_ERROR")
        << " (" << static_cast<int>(result) << ") "
        << (message ? message : "");
    return out.str();
}

void check(CUresult result, const char* operation) {
    if (result != CUDA_SUCCESS) throw std::runtime_error(cuda_error(result, operation));
}

std::vector<unsigned char> read_bytes(const std::string& path) {
    std::ifstream input(path, std::ios::binary);
    if (!input) throw std::runtime_error("cannot open input file: " + path);
    input.seekg(0, std::ios::end);
    const auto size = input.tellg();
    if (size <= 0 || static_cast<std::uint64_t>(size) > 64ull * 1024 * 1024)
        throw std::runtime_error("file size outside CUBIN bound");
    input.seekg(0, std::ios::beg);
    std::vector<unsigned char> data(static_cast<std::size_t>(size));
    input.read(reinterpret_cast<char*>(data.data()), static_cast<std::streamsize>(size));
    if (!input) throw std::runtime_error("short file read: " + path);
    return data;
}

std::vector<std::int32_t> read_ints(const std::string& path) {
    auto bytes = read_bytes(path);
    if (bytes.size() % sizeof(std::int32_t))
        throw std::runtime_error("input descriptor file is not int32 aligned");
    std::vector<std::int32_t> values(bytes.size() / sizeof(std::int32_t));
    std::memcpy(values.data(), bytes.data(), bytes.size());
    return values;
}

void write_ints(const std::string& path, const std::vector<std::int32_t>& values) {
    std::ofstream output(path, std::ios::binary | std::ios::trunc);
    if (!output) throw std::runtime_error("cannot create output file: " + path);
    output.write(reinterpret_cast<const char*>(values.data()),
                 static_cast<std::streamsize>(values.size() * sizeof(std::int32_t)));
    if (!output) throw std::runtime_error("short output write: " + path);
}

struct FrameTicket {
    unsigned frame_index = 0;
    unsigned generation = 0;
    unsigned count = 0;
    std::uint64_t nonce = 0;
};

struct FrameMetrics {
    unsigned frame_index = 0;
    double prep_ms = 0;
    double submit_ms = 0;
    double wait_ms = 0;
    double consume_ms = 0;
    double h2d_ms = 0;
    double zero_ms = 0;
    double kernel_ms = 0;
    double d2h_ms = 0;
};

struct SessionStats {
    double open_ms = 0;
    double close_ms = 0;
    std::uint64_t device_bytes = 0;
    std::uint64_t pinned_bytes = 0;
    std::uint64_t scratch_bound_bytes = 0;
    int local_bytes_per_thread = 0;
    int shared_bytes_per_block = 0;
    int cc_major = 0;
    int cc_minor = 0;
    std::string device_name;
    unsigned cleanup_errors = 0;
    std::string first_cleanup_error;
    bool quarantined = false;
};

class CodecSession {
public:
    CodecSession(const std::vector<unsigned char>& cubin,
                 unsigned blocks_per_frame,
                 unsigned first_frame,
                 unsigned generation)
        : blocks_(blocks_per_frame),
          generation_(generation),
          next_submit_(first_frame),
          next_consume_(first_frame) {
        if (blocks_ == 0 || blocks_ > kMaxBlocks)
            throw std::invalid_argument("block count outside 1..128");
        input_bytes_ = static_cast<std::size_t>(blocks_) * kInputInts * sizeof(std::int32_t);
        output_bytes_ = static_cast<std::size_t>(blocks_) * kOutputInts * sizeof(std::int32_t);
        stats_.device_bytes = input_bytes_ + output_bytes_;
        stats_.pinned_bytes = input_bytes_ + output_bytes_;
        if (stats_.device_bytes > kDeviceCap || stats_.pinned_bytes > kPinnedCap)
            throw std::invalid_argument("session allocation exceeds #17 cap");
        try {
            open(cubin);
        } catch (...) {
            close_noexcept();
            throw;
        }
    }

    ~CodecSession() { close_noexcept(); }
    CodecSession(const CodecSession&) = delete;
    CodecSession& operator=(const CodecSession&) = delete;

    const SessionStats& stats() const { return stats_; }

#ifdef GPU_AV1_F03_TESTING
    // Test-only fault injection: destroy this session's own idle context while
    // retaining its stale handle so close() must quarantine unknown teardown.
    void invalidate_context_for_test() {
        if (!context_) throw std::runtime_error("test context is not initialized");
        check(cuCtxDestroy(context_), "test cuCtxDestroy");
    }
#endif

    FrameTicket submit(unsigned frame_index,
                       unsigned generation,
                       const std::int32_t* input,
                       std::size_t input_ints,
                       FrameMetrics& metrics) {
        if (closed_) throw std::runtime_error("submit on closed session");
        if (in_flight_) throw std::runtime_error("one in-flight frame is the admitted serial bound");
        if (generation != generation_) throw std::runtime_error("stale session generation");
        if (frame_index != next_submit_) throw std::runtime_error("out-of-order or duplicate frame submission");
        if (!input || input_ints != static_cast<std::size_t>(blocks_) * kInputInts)
            throw std::runtime_error("frame descriptor length mismatch");

        const auto start = Clock::now();
        const auto prep_start = Clock::now();
        std::memcpy(host_input_, input, input_bytes_);
        metrics.prep_ms = elapsed_ms(prep_start, Clock::now());

        FrameTicket ticket{frame_index, generation, blocks_, ++nonce_};
        in_flight_ticket_ = ticket;
        in_flight_ = true;
        work_started_ = true;

        check(cuEventRecord(h2d_start_, stream_), "cuEventRecord(h2d_start)");
        check(cuMemcpyHtoDAsync(device_input_, host_input_, input_bytes_, stream_),
              "cuMemcpyHtoDAsync");
        check(cuEventRecord(h2d_end_, stream_), "cuEventRecord(h2d_end)");

        check(cuEventRecord(zero_start_, stream_), "cuEventRecord(zero_start)");
        check(cuMemsetD8Async(device_output_, 0, output_bytes_, stream_), "cuMemsetD8Async");
        check(cuEventRecord(zero_end_, stream_), "cuEventRecord(zero_end)");

        check(cuEventRecord(kernel_start_, stream_), "cuEventRecord(kernel_start)");
        CUdeviceptr input_arg = device_input_;
        CUdeviceptr output_arg = device_output_;
        unsigned count_arg = blocks_;
        void* args[] = {&input_arg, &output_arg, &count_arg};
        check(cuLaunchKernel(function_, blocks_, 1, 1, kThreads, 1, 1, 0,
                             stream_, args, nullptr), "cuLaunchKernel(inverse_blocks)");
        ++launches_;
        check(cuEventRecord(kernel_end_, stream_), "cuEventRecord(kernel_end)");

        check(cuEventRecord(d2h_start_, stream_), "cuEventRecord(d2h_start)");
        check(cuMemcpyDtoHAsync(host_output_, device_output_, output_bytes_, stream_),
              "cuMemcpyDtoHAsync");
        check(cuEventRecord(d2h_end_, stream_), "cuEventRecord(d2h_end)");

        metrics.frame_index = frame_index;
        metrics.submit_ms = elapsed_ms(start, Clock::now());
        ++next_submit_;
        return ticket;
    }

    void wait(const FrameTicket& ticket,
              unsigned generation,
              std::int32_t* output,
              std::size_t output_ints,
              FrameMetrics& metrics) {
        if (closed_) throw std::runtime_error("wait on closed session");
        if (!in_flight_) throw std::runtime_error("wait without in-flight frame");
        if (generation != generation_ || ticket.generation != generation_)
            throw std::runtime_error("stale completion generation");
        if (ticket.nonce != in_flight_ticket_.nonce ||
            ticket.frame_index != in_flight_ticket_.frame_index ||
            ticket.count != blocks_ || ticket.frame_index != next_consume_)
            throw std::runtime_error("completion ticket mismatch");
        if (!output || output_ints != static_cast<std::size_t>(blocks_) * kOutputInts)
            throw std::runtime_error("output descriptor length mismatch");

        const auto wait_start = Clock::now();
        check(cuEventSynchronize(d2h_end_), "cuEventSynchronize(d2h_end)");
        float h2d_ms = 0, zero_ms = 0, kernel_ms = 0, d2h_ms = 0;
        check(cuEventElapsedTime(&h2d_ms, h2d_start_, h2d_end_),
              "cuEventElapsedTime(h2d)");
        check(cuEventElapsedTime(&zero_ms, zero_start_, zero_end_),
              "cuEventElapsedTime(zero)");
        check(cuEventElapsedTime(&kernel_ms, kernel_start_, kernel_end_),
              "cuEventElapsedTime(kernel)");
        check(cuEventElapsedTime(&d2h_ms, d2h_start_, d2h_end_),
              "cuEventElapsedTime(d2h)");
        metrics.h2d_ms = h2d_ms;
        metrics.zero_ms = zero_ms;
        metrics.kernel_ms = kernel_ms;
        metrics.d2h_ms = d2h_ms;
        const auto consume_start = Clock::now();
        std::memcpy(output, host_output_, output_bytes_);
        metrics.consume_ms = elapsed_ms(consume_start, Clock::now());
        metrics.wait_ms = elapsed_ms(wait_start, Clock::now());
        in_flight_ = false;
        ++next_consume_;
    }

    // Cancellation is a fail-closed drain: suppress result publication and
    // wait for actual device completion before releasing pinned/device memory.
    SessionStats cancel() {
        if (closed_) return stats_;
        return close();
    }

    SessionStats close() {
        if (closed_) return stats_;
        const auto start = Clock::now();
        bool synchronized = true;
        if (context_) {
            const CUresult current = cuCtxSetCurrent(context_);
            if (current != CUDA_SUCCESS) {
                record_cleanup(current, "cuCtxSetCurrent");
                synchronized = false;
            }
            if (synchronized && work_started_) {
                const CUresult sync = cuCtxSynchronize();
                if (sync != CUDA_SUCCESS) {
                    record_cleanup(sync, "cuCtxSynchronize");
                    synchronized = false;
                }
            }

            if (synchronized) {
                release_device_resources();
                release_pinned_resources();
                const CUresult destroy = cuCtxDestroy(context_);
                if (destroy != CUDA_SUCCESS) {
                    record_cleanup(destroy, "cuCtxDestroy");
                    stats_.quarantined = true;
                } else {
                    context_ = nullptr;
                }
            } else {
                // If synchronization is unknown, never free DMA-visible pinned
                // buffers. Destroying the context is the only safe recovery.
                const CUresult destroy = cuCtxDestroy(context_);
                if (destroy == CUDA_SUCCESS) {
                    context_ = nullptr;
                    release_pinned_resources();
                } else {
                    record_cleanup(destroy, "cuCtxDestroy");
                    stats_.quarantined = true;
                }
            }
        }
        if (!context_) {
            // Context destruction releases any CUDA-side resources that a
            // failed individual cleanup call may have left behind.
            clear_cuda_handles();
        }
        stats_.close_ms = elapsed_ms(start, Clock::now());
        closed_ = true;
        return stats_;
    }

private:
    void record_cleanup(CUresult code, const char* operation) {
        ++stats_.cleanup_errors;
        if (stats_.first_cleanup_error.empty())
            stats_.first_cleanup_error = cuda_error(code, operation);
    }

    void open(const std::vector<unsigned char>& cubin) {
        const auto start = Clock::now();
        check(cuInit(0), "cuInit");
        check(cuDeviceGet(&device_, 0), "cuDeviceGet");
        char name[256] = {};
        check(cuDeviceGetName(name, sizeof(name), device_), "cuDeviceGetName");
        stats_.device_name = name;
        check(cuDeviceGetAttribute(&stats_.cc_major,
                                   CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR, device_),
              "cuDeviceGetAttribute(CC_MAJOR)");
        check(cuDeviceGetAttribute(&stats_.cc_minor,
                                   CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MINOR, device_),
              "cuDeviceGetAttribute(CC_MINOR)");
        if (stats_.cc_major < 7)
            throw std::runtime_error("E01 kernel requires compute capability 7.0 or newer");

        check(cuCtxCreate(&context_, 0, device_), "cuCtxCreate");
        check(cuModuleLoadData(&module_, cubin.data()), "cuModuleLoadData");
        check(cuModuleGetFunction(&function_, module_, "inverse_blocks"),
              "cuModuleGetFunction(inverse_blocks)");
        check(cuStreamCreate(&stream_, CU_STREAM_NON_BLOCKING), "cuStreamCreate");

        check(cuEventCreate(&h2d_start_, CU_EVENT_DEFAULT), "cuEventCreate(h2d_start)");
        check(cuEventCreate(&h2d_end_, CU_EVENT_DEFAULT), "cuEventCreate(h2d_end)");
        check(cuEventCreate(&zero_start_, CU_EVENT_DEFAULT), "cuEventCreate(zero_start)");
        check(cuEventCreate(&zero_end_, CU_EVENT_DEFAULT), "cuEventCreate(zero_end)");
        check(cuEventCreate(&kernel_start_, CU_EVENT_DEFAULT), "cuEventCreate(kernel_start)");
        check(cuEventCreate(&kernel_end_, CU_EVENT_DEFAULT), "cuEventCreate(kernel_end)");
        check(cuEventCreate(&d2h_start_, CU_EVENT_DEFAULT), "cuEventCreate(d2h_start)");
        check(cuEventCreate(&d2h_end_, CU_EVENT_DEFAULT), "cuEventCreate(d2h_end)");

        check(cuFuncGetAttribute(&stats_.local_bytes_per_thread,
                                 CU_FUNC_ATTRIBUTE_LOCAL_SIZE_BYTES, function_),
              "cuFuncGetAttribute(local)");
        check(cuFuncGetAttribute(&stats_.shared_bytes_per_block,
                                 CU_FUNC_ATTRIBUTE_SHARED_SIZE_BYTES, function_),
              "cuFuncGetAttribute(shared)");
        if (stats_.local_bytes_per_thread < 0 || stats_.shared_bytes_per_block < 0)
            throw std::runtime_error("negative CUDA resource attribute");
        stats_.scratch_bound_bytes = static_cast<std::uint64_t>(blocks_) *
            (static_cast<std::uint64_t>(kThreads) * stats_.local_bytes_per_thread +
             static_cast<std::uint64_t>(stats_.shared_bytes_per_block));
        if (stats_.device_bytes + stats_.scratch_bound_bytes > kDeviceCap ||
            stats_.pinned_bytes > kPinnedCap)
            throw std::runtime_error("aggregate #17 CUDA memory cap exceeded");
        check(cuMemHostAlloc(&host_input_, input_bytes_, CU_MEMHOSTALLOC_PORTABLE),
              "cuMemHostAlloc(input)");
        check(cuMemHostAlloc(&host_output_, output_bytes_, CU_MEMHOSTALLOC_PORTABLE),
              "cuMemHostAlloc(output)");
        check(cuMemAlloc(&device_input_, input_bytes_), "cuMemAlloc(input)");
        check(cuMemAlloc(&device_output_, output_bytes_), "cuMemAlloc(output)");

        stats_.open_ms = elapsed_ms(start, Clock::now());
    }

    void release_device_resources() {
        if (device_output_) {
            const CUresult rc = cuMemFree(device_output_);
            if (rc != CUDA_SUCCESS) record_cleanup(rc, "cuMemFree(device_output_)");
            device_output_ = 0;
        }
        if (device_input_) {
            const CUresult rc = cuMemFree(device_input_);
            if (rc != CUDA_SUCCESS) record_cleanup(rc, "cuMemFree(device_input_)");
            device_input_ = 0;
        }
        if (module_) {
            const CUresult rc = cuModuleUnload(module_);
            if (rc != CUDA_SUCCESS) record_cleanup(rc, "cuModuleUnload(module_)");
            module_ = nullptr;
        }
        if (h2d_start_) destroy_event(h2d_start_);
        if (h2d_end_) destroy_event(h2d_end_);
        if (zero_start_) destroy_event(zero_start_);
        if (zero_end_) destroy_event(zero_end_);
        if (kernel_start_) destroy_event(kernel_start_);
        if (kernel_end_) destroy_event(kernel_end_);
        if (d2h_start_) destroy_event(d2h_start_);
        if (d2h_end_) destroy_event(d2h_end_);
        if (stream_) {
            const CUresult rc = cuStreamDestroy(stream_);
            if (rc != CUDA_SUCCESS) record_cleanup(rc, "cuStreamDestroy(stream_)");
            stream_ = nullptr;
        }
    }

    void destroy_event(CUevent& event) {
        const CUresult rc = cuEventDestroy(event);
        if (rc != CUDA_SUCCESS) record_cleanup(rc, "cuEventDestroy(event)");
        event = nullptr;
    }

    void release_pinned_resources() {
        if (host_output_) {
            const CUresult rc = cuMemFreeHost(host_output_);
            if (rc != CUDA_SUCCESS) record_cleanup(rc, "cuMemFreeHost(host_output_)");
            host_output_ = nullptr;
        }
        if (host_input_) {
            const CUresult rc = cuMemFreeHost(host_input_);
            if (rc != CUDA_SUCCESS) record_cleanup(rc, "cuMemFreeHost(host_input_)");
            host_input_ = nullptr;
        }
    }

    void clear_cuda_handles() {
        device_output_ = 0;
        device_input_ = 0;
        module_ = nullptr;
        stream_ = nullptr;
        h2d_start_ = nullptr;
        h2d_end_ = nullptr;
        zero_start_ = nullptr;
        zero_end_ = nullptr;
        kernel_start_ = nullptr;
        kernel_end_ = nullptr;
        d2h_start_ = nullptr;
        d2h_end_ = nullptr;
    }

    void close_noexcept() noexcept {
        try {
            close();
        } catch (...) {
            stats_.quarantined = true;
            closed_ = true;
        }
    }

    unsigned blocks_ = 0;
    unsigned generation_ = 0;
    unsigned next_submit_ = 0;
    unsigned next_consume_ = 0;
    std::uint64_t nonce_ = 0;
    FrameTicket in_flight_ticket_{};
    bool in_flight_ = false;
    bool work_started_ = false;
    bool closed_ = false;
    std::size_t input_bytes_ = 0;
    std::size_t output_bytes_ = 0;

    CUdevice device_ = 0;
    CUcontext context_ = nullptr;
    CUmodule module_ = nullptr;
    CUfunction function_ = nullptr;
    CUstream stream_ = nullptr;
    CUevent h2d_start_ = nullptr;
    CUevent h2d_end_ = nullptr;
    CUevent zero_start_ = nullptr;
    CUevent zero_end_ = nullptr;
    CUevent kernel_start_ = nullptr;
    CUevent kernel_end_ = nullptr;
    CUevent d2h_start_ = nullptr;
    CUevent d2h_end_ = nullptr;
    CUdeviceptr device_input_ = 0;
    CUdeviceptr device_output_ = 0;
    void* host_input_ = nullptr;
    void* host_output_ = nullptr;
    unsigned launches_ = 0;
    SessionStats stats_{};
};

void print_frame(const FrameMetrics& m) {
    std::cout << "{\"frame\":" << m.frame_index
              << ",\"prep_ms\":" << m.prep_ms
              << ",\"submit_ms\":" << m.submit_ms
              << ",\"wait_ms\":" << m.wait_ms
              << ",\"consume_ms\":" << m.consume_ms
              << ",\"h2d_ms\":" << m.h2d_ms
              << ",\"zero_ms\":" << m.zero_ms
              << ",\"kernel_ms\":" << m.kernel_ms
              << ",\"d2h_ms\":" << m.d2h_ms << "}";
}

template <typename Fn>
void expect_rejection(const std::string& name,
                      const std::string& expected_message,
                      Fn&& operation,
                      std::vector<std::string>& passed) {
    std::string actual_message;
    try {
        operation();
    } catch (const std::exception& error) {
        actual_message = error.what();
    }
    if (actual_message.empty())
        throw std::runtime_error("control did not reject: " + name);
    if (!expected_message.empty() &&
        actual_message.find(expected_message) == std::string::npos)
        throw std::runtime_error("control rejected for wrong reason: " + name +
                                 ": " + actual_message);
    passed.push_back(name);
}

std::vector<std::string> run_contract_controls(
    const std::vector<unsigned char>& cubin,
    const std::int32_t* input,
    std::size_t input_ints,
    std::vector<std::int32_t>& output) {
    std::vector<std::string> passed;
    if (!input || input_ints < kInputInts)
        throw std::invalid_argument("controls input descriptor is incomplete");
    std::vector<std::int32_t> valid_input(input, input + kInputInts);
    FrameMetrics metrics{};

    expect_rejection("zero_block_bound", "block count outside 1..128",
                     [&] { CodecSession invalid(cubin, 0, 0, 1); }, passed);
    expect_rejection("upper_block_bound", "block count outside 1..128",
                     [&] { CodecSession invalid(cubin, 129, 0, 1); }, passed);
    expect_rejection("partial_init_invalid_cubin", "cuModuleLoadData",
                     [&] {
                         const std::vector<unsigned char> invalid_cubin{0, 1, 2, 3};
                         CodecSession partial(invalid_cubin, 1, 0, 1);
                     }, passed);

    {
        CodecSession session(cubin, 1, 0, 7);
        expect_rejection("stale_submit_generation", "stale session generation",
                         [&] { session.submit(0, 8, valid_input.data(),
                                              valid_input.size(), metrics); }, passed);
        expect_rejection("out_of_order_submit", "out-of-order or duplicate",
                         [&] { session.submit(1, 7, valid_input.data(),
                                              valid_input.size(), metrics); }, passed);
        expect_rejection("empty_input_descriptor", "frame descriptor length mismatch",
                         [&] { session.submit(0, 7, valid_input.data(), 0, metrics); }, passed);
        expect_rejection("truncated_input_descriptor", "frame descriptor length mismatch",
                         [&] { session.submit(0, 7, valid_input.data(),
                                              valid_input.size() - 1, metrics); }, passed);

        const FrameTicket ticket = session.submit(0, 7, valid_input.data(),
                                                   valid_input.size(), metrics);
        expect_rejection("inflight_backpressure", "one in-flight frame",
                         [&] { session.submit(0, 7, valid_input.data(),
                                              valid_input.size(), metrics); }, passed);
        expect_rejection("stale_wait_generation", "stale completion generation",
                         [&] { session.wait(ticket, 8, output.data(),
                                            output.size(), metrics); }, passed);
        expect_rejection("empty_output_descriptor", "output descriptor length mismatch",
                         [&] { session.wait(ticket, 7, output.data(), 0, metrics); }, passed);
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
        session.wait(ticket, 7, output.data(), output.size(), metrics);
        passed.push_back("delayed_completion_consumed");
        expect_rejection("duplicate_after_completion", "out-of-order or duplicate",
                         [&] { session.submit(0, 7, valid_input.data(),
                                              valid_input.size(), metrics); }, passed);
        const SessionStats first_close = session.close();
        const SessionStats second_close = session.close();
        if (first_close.cleanup_errors != 0 || first_close.quarantined ||
            second_close.cleanup_errors != 0 || second_close.quarantined)
            throw std::runtime_error("idempotent close cleanup failed");
        passed.push_back("idempotent_close");
    }

#ifdef GPU_AV1_F03_TESTING
    {
        CodecSession uncertain(cubin, 1, 0, 11);
        uncertain.invalidate_context_for_test();
        const SessionStats quarantined = uncertain.close();
        if (!quarantined.quarantined || quarantined.cleanup_errors < 2)
            throw std::runtime_error("unknown teardown was not quarantined");
        passed.push_back("unknown_teardown_quarantined");
    }
#endif

    {
        CodecSession abandoned(cubin, 1, 0, 9);
        FrameMetrics abandoned_metrics{};
        // Closing an abandoned in-flight frame must drain actual GPU work
        // before releasing pinned/device buffers; no result is published.
        const FrameTicket abandoned_ticket = abandoned.submit(
            0, 9, valid_input.data(), valid_input.size(), abandoned_metrics);
        const SessionStats drained = abandoned.cancel();
        if (drained.cleanup_errors != 0 || drained.quarantined)
            throw std::runtime_error("cancel did not safely drain abandoned frame");
        expect_rejection("wait_after_cancel", "wait on closed session",
                         [&] { abandoned.wait(abandoned_ticket, 9, output.data(),
                                              output.size(), abandoned_metrics); }, passed);
        passed.push_back("cancel_drains_inflight_without_publish");
    }
    (void)input_ints;
    return passed;
}

}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc != 7) {
            std::cerr << "usage: session <cubin> <input.bin> <output.bin> <frames> <blocks> <oneshot|persistent>\n";
            return 2;
        }
        const auto cubin = read_bytes(argv[1]);
        const auto input = read_ints(argv[2]);
        const std::string output_path = argv[3];
        const unsigned frames = static_cast<unsigned>(std::stoul(argv[4]));
        const unsigned blocks = static_cast<unsigned>(std::stoul(argv[5]));
        const std::string mode = argv[6];
        if (frames < 2 || frames > 4 || blocks == 0 || blocks > kMaxBlocks)
            throw std::invalid_argument("frame/block count outside admitted bound");
        if (mode != "oneshot" && mode != "persistent" && mode != "controls")
            throw std::invalid_argument("unknown execution mode");
        const std::size_t input_per_frame = static_cast<std::size_t>(blocks) * kInputInts;
        const std::size_t output_per_frame = static_cast<std::size_t>(blocks) * kOutputInts;
        if (input.size() != static_cast<std::size_t>(frames) * input_per_frame)
            throw std::invalid_argument("input frame count/size mismatch");
        std::vector<std::int32_t> output(static_cast<std::size_t>(frames) * output_per_frame, 0);
        if (mode == "controls") {
            if (blocks != 1 || frames != 2)
                throw std::invalid_argument("controls mode requires exactly 2 frames and 1 block");
            std::vector<std::int32_t> control_output(kOutputInts, 0);
            const auto controls = run_contract_controls(
                cubin, input.data(), input_per_frame, control_output);
            write_ints(output_path, control_output);
            std::cout << "{\"status\":\"OK\",\"mode\":\"controls\",\"control_count\":"
                      << controls.size() << ",\"controls\":[";
            for (std::size_t i = 0; i < controls.size(); ++i) {
                if (i) std::cout << ",";
                std::cout << "\"";
                for (char ch : controls[i]) {
                    if (ch == '\\' || ch == '\"') std::cout << '\\';
                    std::cout << ch;
                }
                std::cout << "\"";
            }
            std::cout << "]}\n";
            return 0;
        }
        std::vector<FrameMetrics> metrics(frames);
        SessionStats totals{};
        double open_ms_total = 0;
        double close_ms_total = 0;
        unsigned cleanup_errors = 0;
        bool quarantined = false;
        unsigned launches = 0;

        const auto session_start = Clock::now();
        const bool persistent = mode == "persistent";
        double session_wall_ms = 0;
        run_and_publish(persistent ? 1u : frames,
            [&](unsigned group) {
                const unsigned first = persistent ? 0u : group;
                const unsigned end = persistent ? frames : group + 1;
                CodecSession session(cubin, blocks, first, 1);
                const auto opened = session.stats();
                if (group == 0) totals = opened;
                open_ms_total += opened.open_ms;
                for (unsigned frame = first; frame < end; ++frame) {
                    const auto* in = input.data() + static_cast<std::size_t>(frame) * input_per_frame;
                    auto* out = output.data() + static_cast<std::size_t>(frame) * output_per_frame;
                    auto ticket = session.submit(frame, 1, in, input_per_frame, metrics[frame]);
                    session.wait(ticket, 1, out, output_per_frame, metrics[frame]);
                    ++launches;
                }
                const auto closed = session.close();
                close_ms_total += closed.close_ms;
                cleanup_errors += closed.cleanup_errors;
                quarantined = quarantined || closed.quarantined;
                return closed;
            },
            [&] {
                session_wall_ms = elapsed_ms(session_start, Clock::now());
                write_ints(output_path, output);
            });

        std::cout << std::fixed << std::setprecision(6);
        std::cout << "{\"status\":\"" << ((cleanup_errors == 0 && !quarantined) ? "OK" : "CLEANUP_FAILURE")
                  << "\",\"mode\":\"" << mode
                  << "\",\"frames\":" << frames
                  << ",\"blocks_per_frame\":" << blocks
                  << ",\"device\":\"" << totals.device_name
                  << "\",\"cc_major\":" << totals.cc_major
                  << ",\"cc_minor\":" << totals.cc_minor
                  << ",\"session_wall_ms\":" << session_wall_ms
                  << ",\"open_ms_total\":" << open_ms_total
                  << ",\"close_ms_total\":" << close_ms_total
                  << ",\"device_bytes\":" << totals.device_bytes
                  << ",\"pinned_bytes\":" << totals.pinned_bytes
                  << ",\"scratch_bound_bytes\":" << totals.scratch_bound_bytes
                  << ",\"local_bytes_per_thread\":" << totals.local_bytes_per_thread
                  << ",\"shared_bytes_per_block\":" << totals.shared_bytes_per_block
                  << ",\"launches\":" << launches
                  << ",\"cleanup_errors\":" << cleanup_errors
                  << ",\"quarantined\":" << (quarantined ? "true" : "false")
                  << ",\"frames_metrics\":[";
        for (unsigned i = 0; i < frames; ++i) {
            if (i) std::cout << ",";
            print_frame(metrics[i]);
        }
        std::cout << "]}\n";
        return (cleanup_errors == 0 && !quarantined) ? 0 : 3;
    } catch (const std::exception& error) {
        std::cerr << "{\"status\":\"FAIL\",\"error\":\"" << error.what() << "\"}\n";
        return 1;
    }
}
