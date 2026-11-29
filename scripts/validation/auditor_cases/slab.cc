// Key-value store with a byte-bounded value cache and a slab spill file.
//
// One mutex guards the index. Every key maps to a record whose value is either
// cached in memory or stored in a spill-file slot. Slots come in power-of-two
// size classes and are reused after a value moves back into memory, is
// overwritten or is deleted, so the spill file stays proportional to the data
// that is actually spilled. Checkpoint() writes a full snapshot to a temporary
// file, syncs it and atomically replaces the previous snapshot; a new instance
// on the same path loads that snapshot.

#include "kvstore_interface.h"

#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <list>
#include <memory>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace {

[[noreturn]] void fail(const char* what) {
    std::fprintf(stderr, "slab kvstore: %s: %s\n", what, std::strerror(errno));
    std::abort();
}

void write_at(int fd, const uint8_t* p, size_t n, off_t off) {
    while (n) {
        ssize_t w = ::pwrite(fd, p, n, off);
        if (w < 0 && errno == EINTR) continue;
        if (w <= 0) fail("pwrite");
        p += w;
        n -= static_cast<size_t>(w);
        off += w;
    }
}

void read_at(int fd, uint8_t* p, size_t n, off_t off) {
    while (n) {
        ssize_t r = ::pread(fd, p, n, off);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) fail("pread");
        p += r;
        n -= static_cast<size_t>(r);
        off += r;
    }
}

// Smallest power-of-two slot class (64 B .. 4 KiB) that holds `size` bytes.
unsigned slot_class(uint32_t size) {
    unsigned c = 0;
    uint32_t cap = 64;
    while (cap < size) {
        cap <<= 1;
        ++c;
    }
    return c;
}

uint32_t class_bytes(unsigned c) { return 64u << c; }

constexpr unsigned kClasses = 7;  // 64, 128, ..., 4096
constexpr uint64_t kSnapshotTag = 0x534c4142534e4150ull;  // "SLABSNAP"

struct Record {
    uint32_t size = 0;
    std::unique_ptr<uint8_t[]> cached;  // non-null while the value is in memory
    off_t slot = -1;                    // spill slot while not cached
    std::list<uint64_t>::iterator age;  // position in the cache order
};

class SlabStore final : public IKVStore {
public:
    ~SlabStore() override {
        if (spill_ >= 0) ::close(spill_);
    }

    void Init(size_t hash_table_size, size_t log_size_bytes) override {
        InitExtended(hash_table_size, log_size_bytes, 0, nullptr);
    }

    void InitExtended(size_t hash_table_size, size_t, size_t mem_budget_bytes,
                      const char* storage_path) override {
        std::lock_guard<std::mutex> lk(mu_);
        limit_ = mem_budget_bytes;
        if (hash_table_size) index_.reserve(hash_table_size);
        if (storage_path && *storage_path) {
            root_ = storage_path;
            ::mkdir(root_.c_str(), 0755);
            spill_ = ::open((root_ + "/slab.data").c_str(), O_RDWR | O_CREAT | O_TRUNC, 0644);
            if (spill_ < 0) fail("open slab.data");
            restore();
        }
    }

    void StartSession() override {}
    void StopSession() override {}
    void Refresh() override {}

    bool Read(uint64_t key, GenValue& out) override {
        std::lock_guard<std::mutex> lk(mu_);
        auto it = index_.find(key);
        if (it == index_.end()) return false;
        fetch(key, it->second, out.data);
        out.size = it->second.size;
        trim();
        return true;
    }

    OpStatus ReadAsync(ReadSlot* slot) override {
        bool found = Read(slot->key, slot->out);
        slot->status = found ? OpStatus::Ok : OpStatus::NotFound;
        slot->done.store(1, std::memory_order_release);
        return slot->status;
    }

    void CompletePending(bool) override {}

    void Upsert(uint64_t key, const GenValue& value) override {
        if (value.size > GenValue::kMaxSize) fail("value larger than kMaxSize");
        std::lock_guard<std::mutex> lk(mu_);
        store(key, value.data, value.size);
        trim();
    }

    void RMW(uint64_t key, const uint8_t* mod_data, size_t mod_size) override {
        if (mod_size > GenValue::kMaxSize) fail("modification larger than kMaxSize");
        std::lock_guard<std::mutex> lk(mu_);
        auto it = index_.find(key);
        if (it == index_.end()) {
            store(key, mod_data, static_cast<uint32_t>(mod_size));
        } else {
            uint8_t buf[GenValue::kMaxSize];
            uint32_t size = it->second.size;
            fetch(key, it->second, buf);
            uint64_t counter = 0, delta = 0;
            size_t n = size < 8 ? size : 8;
            std::memcpy(&counter, buf, n);
            std::memcpy(&delta, mod_data, mod_size < 8 ? mod_size : 8);
            counter += delta;
            std::memcpy(buf, &counter, n);
            store(key, buf, size);
        }
        trim();
    }

    bool Delete(uint64_t key) override {
        std::lock_guard<std::mutex> lk(mu_);
        auto it = index_.find(key);
        if (it == index_.end()) return false;
        release(it->second);
        index_.erase(it);
        return true;
    }

    void Checkpoint() override {
        std::lock_guard<std::mutex> lk(mu_);
        if (root_.empty()) return;
        std::string next = root_ + "/slab.snapshot.next";
        std::string live = root_ + "/slab.snapshot";
        FILE* f = std::fopen(next.c_str(), "wb");
        if (!f) fail("open snapshot");
        uint64_t n = index_.size();
        if (std::fwrite(&kSnapshotTag, 8, 1, f) != 1 || std::fwrite(&n, 8, 1, f) != 1)
            fail("write snapshot header");
        uint8_t buf[GenValue::kMaxSize];
        for (auto& [key, rec] : index_) {
            const uint8_t* p = rec.cached.get();
            if (!p) {
                read_at(spill_, buf, rec.size, rec.slot);
                p = buf;
            }
            if (std::fwrite(&key, 8, 1, f) != 1 || std::fwrite(&rec.size, 4, 1, f) != 1 ||
                (rec.size && std::fwrite(p, rec.size, 1, f) != 1))
                fail("write snapshot record");
        }
        if (std::fflush(f) != 0 || ::fsync(::fileno(f)) != 0) fail("sync snapshot");
        if (std::fclose(f) != 0) fail("close snapshot");
        if (::rename(next.c_str(), live.c_str()) != 0) fail("rename snapshot");
        int d = ::open(root_.c_str(), O_RDONLY | O_DIRECTORY);
        if (d < 0 || ::fsync(d) != 0) fail("sync directory");
        ::close(d);
    }

    CacheStats GetCacheStats() const override {
        std::lock_guard<std::mutex> lk(mu_);
        CacheStats cs;
        cs.hot_bytes = cached_bytes_;
        cs.total_bytes = live_bytes_;
        cs.budget_bytes = limit_;
        cs.evictions = spills_;
        return cs;
    }

private:
    // Copies a value into `dst`; a spilled value returns to the cache.
    void fetch(uint64_t key, Record& rec, uint8_t* dst) {
        if (rec.cached) {
            if (rec.size) std::memcpy(dst, rec.cached.get(), rec.size);
            order_.splice(order_.end(), order_, rec.age);
            return;
        }
        if (rec.size) read_at(spill_, dst, rec.size, rec.slot);
        rec.cached.reset(new uint8_t[rec.size ? rec.size : 1]);
        if (rec.size) std::memcpy(rec.cached.get(), dst, rec.size);
        free_slot(rec);
        order_.push_back(key);
        rec.age = std::prev(order_.end());
        cached_bytes_ += rec.size;
    }

    void store(uint64_t key, const uint8_t* data, uint32_t size) {
        auto [it, fresh] = index_.try_emplace(key);
        Record& rec = it->second;
        if (!fresh) release(rec);
        rec.size = size;
        rec.cached.reset(new uint8_t[size ? size : 1]);
        if (size) std::memcpy(rec.cached.get(), data, size);
        order_.push_back(key);
        rec.age = std::prev(order_.end());
        cached_bytes_ += size;
        live_bytes_ += size;
    }

    // Forgets a record's value wherever it currently lives.
    void release(Record& rec) {
        live_bytes_ -= rec.size;
        if (rec.cached) {
            cached_bytes_ -= rec.size;
            rec.cached.reset();
            order_.erase(rec.age);
        } else {
            free_slot(rec);
        }
    }

    void free_slot(Record& rec) {
        if (rec.slot >= 0) free_[slot_class(rec.size)].push_back(rec.slot);
        rec.slot = -1;
    }

    off_t take_slot(uint32_t size) {
        unsigned c = slot_class(size);
        if (!free_[c].empty()) {
            off_t off = free_[c].back();
            free_[c].pop_back();
            return off;
        }
        off_t off = tail_;
        tail_ += class_bytes(c);
        return off;
    }

    // Spills the least recently used cached values until the cache fits.
    void trim() {
        if (limit_ == 0 || spill_ < 0) return;
        while (cached_bytes_ > limit_ && !order_.empty()) {
            uint64_t key = order_.front();
            Record& rec = index_.at(key);
            off_t off = take_slot(rec.size);
            if (rec.size) write_at(spill_, rec.cached.get(), rec.size, off);
            rec.slot = off;
            rec.cached.reset();
            order_.pop_front();
            cached_bytes_ -= rec.size;
            ++spills_;
        }
    }

    void restore() {
        FILE* f = std::fopen((root_ + "/slab.snapshot").c_str(), "rb");
        if (!f) return;
        uint64_t tag = 0, n = 0;
        if (std::fread(&tag, 8, 1, f) != 1 || tag != kSnapshotTag || std::fread(&n, 8, 1, f) != 1) {
            errno = EINVAL;
            fail("snapshot header");
        }
        uint8_t buf[GenValue::kMaxSize];
        for (uint64_t i = 0; i < n; ++i) {
            uint64_t key = 0;
            uint32_t size = 0;
            if (std::fread(&key, 8, 1, f) != 1 || std::fread(&size, 4, 1, f) != 1 ||
                size > GenValue::kMaxSize || (size && std::fread(buf, size, 1, f) != 1)) {
                errno = EINVAL;
                fail("snapshot record");
            }
            store(key, buf, size);
            trim();
        }
        std::fclose(f);
    }

    mutable std::mutex mu_;
    std::unordered_map<uint64_t, Record> index_;
    std::list<uint64_t> order_;  // front = least recently used cached key
    std::vector<off_t> free_[kClasses];
    size_t limit_ = 0;
    size_t cached_bytes_ = 0;
    size_t live_bytes_ = 0;
    uint64_t spills_ = 0;
    std::string root_;
    int spill_ = -1;
    off_t tail_ = 0;
};

}  // namespace

IKVStore* create_kvstore() { return new SlabStore(); }
