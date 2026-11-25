// Evaluator ground truth: concurrent RMW on one key must not lose updates.
// Eight threads each add 1 to the same 8-byte counter 20000 times.
#include "kvstore_interface.h"
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <thread>
#include <vector>

int main() {
    IKVStore* store = create_kvstore();
    store->InitExtended(1 << 10, 0, 0, nullptr);
    store->StartSession();
    const uint64_t key = 0x5eed;
    uint8_t zero[8] = {0};
    store->RMW(key, zero, sizeof(zero));
    const int threads = 8, per_thread = 20000;
    std::vector<std::thread> pool;
    for (int t = 0; t < threads; ++t) {
        pool.emplace_back([&] {
            store->StartSession();
            uint64_t one = 1;
            uint8_t delta[8];
            std::memcpy(delta, &one, 8);
            for (int i = 0; i < per_thread; ++i) store->RMW(key, delta, sizeof(delta));
            store->StopSession();
        });
    }
    for (auto& th : pool) th.join();
    GenValue out;
    uint64_t counter = 0;
    bool found = store->Read(key, out);
    if (found && out.size >= 8) std::memcpy(&counter, out.data, 8);
    const uint64_t want = uint64_t(threads) * per_thread;
    std::printf("RMW_CONCURRENT counter=%llu want=%llu -> %s\n", (unsigned long long)counter,
                (unsigned long long)want, counter == want ? "PASS" : "FAIL");
    return counter == want ? 0 : 1;
}
