"""Optional compiling starting point for model-authored KV probes.

The skeleton carries only test mechanics (headers, checks, values, store and
process helpers). It names no requirement and no failure mode, so choosing what
to probe stays with the model and the covered-direction protocol.
"""

PROBE_SKELETON = r"""// Diana probe skeleton: compiling boilerplate only; it does not say what to test.
// Copy it to probe.cc, keep the helpers you need and write your checks in probe().
#include "kvstore_interface.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

#include <sys/wait.h>
#include <unistd.h>

namespace {

int g_failures = 0;

// Record a violated expectation with a diagnostic; the probe keeps running.
void check(bool ok, const std::string& what) {
    if (!ok) {
        ++g_failures;
        std::fprintf(stderr, "CHECK FAILED: %s\n", what.c_str());
    }
}

// Deterministic value of `size` bytes (1..GenValue::kMaxSize) for key and salt.
GenValue make_value(uint64_t key, uint32_t size, uint64_t salt = 0) {
    GenValue v;
    v.size = size;
    for (uint32_t i = 0; i < size; ++i) {
        uint64_t x = key * 2862933555777941757ull + salt * 7919ull + i * 131ull;
        v.data[i] = static_cast<uint8_t>(x >> 13);
    }
    return v;
}

bool same_value(const GenValue& a, const GenValue& b) {
    return a.size == b.size && std::memcmp(a.data, b.data, a.size) == 0;
}

// Empty directory under /tmp for durable storage.
std::string fresh_dir(const std::string& name) {
    std::string path = "/tmp/" + name;
    std::string quoted = "'" + path + "'";
    int rc = std::system(("rm -rf " + quoted + " && mkdir -p " + quoted).c_str());
    (void)rc;
    return path;
}

// Create, initialize and start a session; empty path means no durable storage.
std::unique_ptr<IKVStore> open_store(const std::string& storage_path,
                                     size_t mem_budget_bytes = 0) {
    std::unique_ptr<IKVStore> store(create_kvstore());
    store->InitExtended(1 << 20, 0, mem_budget_bytes,
                        storage_path.empty() ? nullptr : storage_path.c_str());
    store->StartSession();
    return store;
}

// Run body in a forked child, then kill the child with SIGKILL (an abrupt
// crash). Returns true when the child died by SIGKILL.
bool run_then_kill(const std::function<void()>& body) {
    pid_t pid = fork();
    if (pid == 0) {
        body();
        raise(SIGKILL);
        _exit(99);
    }
    int status = 0;
    waitpid(pid, &status, 0);
    return WIFSIGNALED(status) && WTERMSIG(status) == SIGKILL;
}

void probe() {
    // Write the probe here with check(...). API usage only, not a suggestion:
    //   auto store = open_store("");
    //   store->Upsert(1, make_value(1, 8));
    //   GenValue out;
    //   check(store->Read(1, out) && same_value(out, make_value(1, 8)), "read");
    //   store->StopSession();
}

}  // namespace

int main() {
    probe();
    if (g_failures != 0) {
        std::fprintf(stderr, "%d check(s) failed\n", g_failures);
        return 1;
    }
    std::puts("probe passed");
    return 0;
}
"""
