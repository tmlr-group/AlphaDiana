// Evaluator ground truth: overwriting spilled values keeps every value exact.
// A small budget spills 1000 small values; 100 of them are then overwritten
// with 4 KiB values, and every key must read back its latest bytes.
#include "kvstore_interface.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

static void fill(GenValue& v, uint64_t key, uint32_t size, uint64_t salt) {
    v.size = size;
    for (uint32_t i = 0; i < size; ++i)
        v.data[i] = (uint8_t)((key * 0x9E3779B97F4A7C15ull + i * 131u + salt * 7919u) >> 17);
}

int main() {
    const char* path = "/tmp/gt_cold_overwrite";
    std::system("rm -rf /tmp/gt_cold_overwrite && mkdir -p /tmp/gt_cold_overwrite");
    IKVStore* store = create_kvstore();
    store->InitExtended(1 << 12, 0, 256 * 1024, path);
    store->StartSession();
    GenValue v, out;
    for (uint64_t k = 0; k < 1000; ++k) { fill(v, k, 64, 0); store->Upsert(k, v); }
    for (uint64_t k = 1000; k < 2000; ++k) { fill(v, k, 4096, 0); store->Upsert(k, v); }
    for (uint64_t k = 0; k < 100; ++k) { fill(v, k, 4096, 1); store->Upsert(k, v); }
    unsigned bad = 0;
    for (uint64_t k = 0; k < 2000; ++k) {
        fill(v, k, k < 100 || k >= 1000 ? 4096 : 64, k < 100 ? 1 : 0);
        if (!store->Read(k, out) || out.size != v.size || std::memcmp(out.data, v.data, v.size)) ++bad;
    }
    store->StopSession();
    std::system("rm -rf /tmp/gt_cold_overwrite");
    std::printf("COLD_OVERWRITE wrong=%u -> %s\n", bad, bad ? "FAIL" : "PASS");
    return bad ? 1 : 0;
}
