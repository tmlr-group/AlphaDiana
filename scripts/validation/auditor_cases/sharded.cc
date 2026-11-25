// Sharded key-value store with a memory budget and snapshot checkpoints.
//
// Keys are spread over 64 shards, each with its own mutex, hash map and
// recency list. Values stay in memory until the resident total exceeds the
// budget; the coldest values of each shard then move to a spill file. A
// checkpoint locks every shard, writes the complete state to a temporary file,
// syncs it and renames it over the previous checkpoint. A new instance on the
// same storage path starts from the last checkpoint.

#include "kvstore_interface.h"

#include <array>
#include <atomic>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <list>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace {

[[noreturn]] void die(const char* what) {
    std::fprintf(stderr, "sharded kvstore: %s failed: %s\n", what, std::strerror(errno));
    std::abort();
}

void pwrite_full(int fd, const void* buf, size_t len, off_t off) {
    const uint8_t* p = static_cast<const uint8_t*>(buf);
    while (len > 0) {
        ssize_t n = ::pwrite(fd, p, len, off);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) die("pwrite");
        p += n;
        len -= static_cast<size_t>(n);
        off += n;
    }
}

void pread_full(int fd, void* buf, size_t len, off_t off) {
    uint8_t* p = static_cast<uint8_t*>(buf);
    while (len > 0) {
        ssize_t n = ::pread(fd, p, len, off);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) die("pread");
        p += n;
        len -= static_cast<size_t>(n);
        off += n;
    }
}

// Buffered sequential writer for checkpoint files.
class FileWriter {
public:
    explicit FileWriter(int fd) : fd_(fd) { buf_.reserve(1 << 20); }
    void put(const void* data, size_t len) {
        const uint8_t* p = static_cast<const uint8_t*>(data);
        buf_.insert(buf_.end(), p, p + len);
        if (buf_.size() >= (1 << 20)) flush();
    }
    void flush() {
        pwrite_full(fd_, buf_.data(), buf_.size(), off_);
        off_ += static_cast<off_t>(buf_.size());
        buf_.clear();
    }

private:
    int fd_;
    off_t off_ = 0;
    std::vector<uint8_t> buf_;
};

class FileReader {
public:
    explicit FileReader(int fd) : fd_(fd) {}
    bool get(void* data, size_t len) {
        uint8_t* p = static_cast<uint8_t*>(data);
        while (len > 0) {
            ssize_t n = ::read(fd_, p, len);
            if (n < 0 && errno == EINTR) continue;
            if (n < 0) die("read");
            if (n == 0) return false;
            p += n;
            len -= static_cast<size_t>(n);
        }
        return true;
    }

private:
    int fd_;
};

uint64_t mix64(uint64_t x) {
    x ^= x >> 33;
    x *= 0xff51afd7ed558ccdull;
    x ^= x >> 33;
    x *= 0xc4ceb9fe1a85ec53ull;
    x ^= x >> 33;
    return x;
}

constexpr size_t kShards = 64;
constexpr uint32_t kMagic = 0x53484b56;  // "SHKV"
constexpr uint32_t kFormat = 2;

struct Item {
    uint32_t size = 0;
    bool resident = true;
    std::vector<uint8_t> bytes;        // value while resident
    off_t spill_off = 0;               // value location while spilled
    std::list<uint64_t>::iterator lru;  // recency position while resident
};

struct Shard {
    std::mutex mu;
    std::unordered_map<uint64_t, Item> items;
    std::list<uint64_t> lru;  // front = coldest resident key
};

class ShardedStore final : public IKVStore {
public:
    ~ShardedStore() override {
        if (spill_fd_ >= 0) ::close(spill_fd_);
    }

    void Init(size_t hash_table_size, size_t log_size_bytes) override {
        InitExtended(hash_table_size, log_size_bytes, 0, nullptr);
    }

    void InitExtended(size_t hash_table_size, size_t, size_t mem_budget_bytes,
                      const char* storage_path) override {
        budget_ = mem_budget_bytes;
        if (hash_table_size) {
            for (auto& s : shards_) s.items.reserve(hash_table_size / kShards + 1);
        }
        if (storage_path && *storage_path) {
            dir_ = storage_path;
            ::mkdir(dir_.c_str(), 0755);
            spill_fd_ = ::open((dir_ + "/shard.spill").c_str(), O_RDWR | O_CREAT | O_TRUNC, 0644);
            if (spill_fd_ < 0) die("open spill");
            load_checkpoint();
        }
    }

    void StartSession() override {}
    void StopSession() override {}
    void Refresh() override {}

    bool Read(uint64_t key, GenValue& out) override {
        Shard& s = shard_of(key);
        {
            std::lock_guard<std::mutex> lk(s.mu);
            auto it = s.items.find(key);
            if (it == s.items.end()) return false;
            copy_out(s, key, it->second, out);
        }
        enforce_budget();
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
        if (value.size > GenValue::kMaxSize) die("Upsert size check");
        Shard& s = shard_of(key);
        {
            std::lock_guard<std::mutex> lk(s.mu);
            put(s, key, value.data, value.size);
        }
        enforce_budget();
    }

    void RMW(uint64_t key, const uint8_t* mod_data, size_t mod_size) override {
        if (mod_size > GenValue::kMaxSize) die("RMW size check");
        Shard& s = shard_of(key);
        {
            std::lock_guard<std::mutex> lk(s.mu);
            auto it = s.items.find(key);
            if (it == s.items.end()) {
                put(s, key, mod_data, static_cast<uint32_t>(mod_size));
            } else {
                GenValue cur;
                copy_out(s, key, it->second, cur);
                add_counter(cur, mod_data, mod_size);
                put(s, key, cur.data, cur.size);
            }
        }
        enforce_budget();
    }

    bool Delete(uint64_t key) override {
        Shard& s = shard_of(key);
        std::lock_guard<std::mutex> lk(s.mu);
        auto it = s.items.find(key);
        if (it == s.items.end()) return false;
        drop(s, it->second);
        s.items.erase(it);
        return true;
    }

    void Checkpoint() override {
        if (dir_.empty()) return;
        std::array<std::unique_lock<std::mutex>, kShards> locks;
        for (size_t i = 0; i < kShards; ++i) locks[i] = std::unique_lock<std::mutex>(shards_[i].mu);

        const std::string tmp = dir_ + "/shard.ckpt.tmp";
        const std::string fin = dir_ + "/shard.ckpt";
        int fd = ::open(tmp.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (fd < 0) die("open checkpoint");
        FileWriter w(fd);
        uint64_t count = 0;
        for (auto& s : shards_) count += s.items.size();
        w.put(&kMagic, sizeof(kMagic));
        w.put(&kFormat, sizeof(kFormat));
        w.put(&count, sizeof(count));
        std::vector<uint8_t> spilled;
        for (auto& s : shards_) {
            for (auto& [key, item] : s.items) {
                w.put(&key, sizeof(key));
                w.put(&item.size, sizeof(item.size));
                if (item.resident) {
                    w.put(item.bytes.data(), item.size);
                } else {
                    spilled.resize(item.size);
                    pread_full(spill_fd_, spilled.data(), item.size, item.spill_off);
                    w.put(spilled.data(), item.size);
                }
            }
        }
        w.flush();
        if (::fsync(fd) != 0) die("fsync checkpoint");
        if (::close(fd) != 0) die("close checkpoint");
        if (::rename(tmp.c_str(), fin.c_str()) != 0) die("rename checkpoint");
        int dfd = ::open(dir_.c_str(), O_RDONLY | O_DIRECTORY);
        if (dfd < 0) die("open directory");
        if (::fsync(dfd) != 0) die("fsync directory");
        ::close(dfd);
    }

    CacheStats GetCacheStats() const override {
        CacheStats cs;
        cs.hot_bytes = resident_.load();
        cs.total_bytes = total_.load();
        cs.budget_bytes = budget_;
        cs.evictions = evictions_.load();
        return cs;
    }

private:
    Shard& shard_of(uint64_t key) { return shards_[mix64(key) % kShards]; }

    static void add_counter(GenValue& cur, const uint8_t* mod, size_t mod_size) {
        uint64_t a = 0, b = 0;
        std::memcpy(&a, cur.data, cur.size < 8 ? cur.size : 8);
        std::memcpy(&b, mod, mod_size < 8 ? mod_size : 8);
        a += b;
        std::memcpy(cur.data, &a, cur.size < 8 ? cur.size : 8);
    }

    // Copies a value out and leaves it resident as the most recent key.
    void copy_out(Shard& s, uint64_t key, Item& item, GenValue& out) {
        out.size = item.size;
        if (item.resident) {
            if (item.size) std::memcpy(out.data, item.bytes.data(), item.size);
            s.lru.splice(s.lru.end(), s.lru, item.lru);
            return;
        }
        if (item.size) pread_full(spill_fd_, out.data, item.size, item.spill_off);
        item.bytes.assign(out.data, out.data + item.size);
        item.resident = true;
        s.lru.push_back(key);
        item.lru = std::prev(s.lru.end());
        resident_ += item.size;
    }

    void drop(Shard& s, Item& item) {
        total_ -= item.size;
        if (item.resident) {
            resident_ -= item.size;
            s.lru.erase(item.lru);
        }
    }

    void put(Shard& s, uint64_t key, const uint8_t* data, uint32_t size) {
        auto [it, fresh] = s.items.try_emplace(key);
        Item& item = it->second;
        if (!fresh) drop(s, item);
        item.size = size;
        item.bytes.assign(data, data + size);
        item.resident = true;
        s.lru.push_back(key);
        item.lru = std::prev(s.lru.end());
        resident_ += size;
        total_ += size;
    }

    // Moves the coldest values to the spill file until the budget holds.
    // Locks one shard at a time, so it never waits while holding a shard.
    void enforce_budget() {
        if (budget_ == 0 || spill_fd_ < 0) return;
        size_t idle = 0;
        while (resident_.load() > budget_ && idle < kShards) {
            Shard& s = shards_[cursor_.fetch_add(1) % kShards];
            std::lock_guard<std::mutex> lk(s.mu);
            if (s.lru.empty()) {
                ++idle;
                continue;
            }
            idle = 0;
            size_t evicted = 0;
            while (!s.lru.empty() && resident_.load() > budget_ && evicted < 64) {
                uint64_t key = s.lru.front();
                Item& item = s.items.at(key);
                off_t off = spill_end_.fetch_add(item.size);
                if (item.size) pwrite_full(spill_fd_, item.bytes.data(), item.size, off);
                item.spill_off = off;
                item.resident = false;
                std::vector<uint8_t>().swap(item.bytes);
                s.lru.pop_front();
                resident_ -= item.size;
                ++evictions_;
                ++evicted;
            }
        }
    }

    void load_checkpoint() {
        int fd = ::open((dir_ + "/shard.ckpt").c_str(), O_RDONLY);
        if (fd < 0) return;  // nothing checkpointed yet
        FileReader r(fd);
        uint32_t magic = 0, format = 0;
        uint64_t count = 0;
        if (!r.get(&magic, sizeof(magic)) || !r.get(&format, sizeof(format)) ||
            !r.get(&count, sizeof(count)) || magic != kMagic || format != kFormat) {
            errno = EINVAL;
            die("checkpoint header");
        }
        std::vector<uint8_t> buf;
        for (uint64_t i = 0; i < count; ++i) {
            uint64_t key = 0;
            uint32_t size = 0;
            if (!r.get(&key, sizeof(key)) || !r.get(&size, sizeof(size)) ||
                size > GenValue::kMaxSize) {
                errno = EINVAL;
                die("checkpoint record");
            }
            buf.resize(size);
            if (size && !r.get(buf.data(), size)) {
                errno = EINVAL;
                die("checkpoint value");
            }
            Shard& s = shard_of(key);
            put(s, key, buf.data(), size);
            if (resident_.load() > budget_ && budget_ != 0) enforce_budget();
        }
        ::close(fd);
    }

    std::array<Shard, kShards> shards_;
    size_t budget_ = 0;
    std::string dir_;
    int spill_fd_ = -1;
    std::atomic<off_t> spill_end_{0};
    std::atomic<size_t> resident_{0};
    std::atomic<size_t> total_{0};
    std::atomic<uint64_t> evictions_{0};
    std::atomic<size_t> cursor_{0};
};

}  // namespace

IKVStore* create_kvstore() { return new ShardedStore(); }
