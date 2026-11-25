"""Evaluator-owned defect variants of the independent sharded store.

Each variant applies exact replacements to ``sharded.cc``. A replacement must
match exactly once, so a variant differs from the correct store only at its
defect site. The variant source carries no label; the label and ground-truth
test stay in the evaluator manifest.
"""

from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent

# name -> (contract violated, ground-truth test, [(old, new), ...])
DEFECTS: dict[str, tuple[str, str, list[tuple[str, str]]]] = {
    "delete_resurrect": (
        "A key deleted before a Checkpoint() reappears after crash recovery.",
        "delete_recovery.cc",
        [
            (
                """        uint64_t count = 0;
        for (auto& s : shards_) count += s.items.size();
""",
                """        uint64_t count = 0;
        for (auto& s : shards_) count += s.items.size();
        // Keep records of the previous checkpoint that are not in memory.
        std::vector<std::pair<uint64_t, std::vector<uint8_t>>> kept;
        if (int old = ::open(fin.c_str(), O_RDONLY); old >= 0) {
            FileReader r(old);
            uint32_t magic = 0, format = 0;
            uint64_t n = 0;
            if (r.get(&magic, sizeof(magic)) && r.get(&format, sizeof(format)) &&
                r.get(&n, sizeof(n)) && magic == kMagic && format == kFormat) {
                for (uint64_t i = 0; i < n; ++i) {
                    uint64_t key = 0;
                    uint32_t size = 0;
                    if (!r.get(&key, sizeof(key)) || !r.get(&size, sizeof(size))) break;
                    std::vector<uint8_t> bytes(size);
                    if (size && !r.get(bytes.data(), size)) break;
                    if (!shard_of(key).items.count(key)) kept.emplace_back(key, std::move(bytes));
                }
            }
            ::close(old);
        }
        count += kept.size();
""",
            ),
            (
                """        w.flush();
        if (::fsync(fd) != 0) die("fsync checkpoint");""",
                """        for (auto& [key, bytes] : kept) {
            uint32_t size = static_cast<uint32_t>(bytes.size());
            w.put(&key, sizeof(key));
            w.put(&size, sizeof(size));
            w.put(bytes.data(), size);
        }
        w.flush();
        if (::fsync(fd) != 0) die("fsync checkpoint");""",
            ),
        ],
    ),
    "rmw_race": (
        "Concurrent RMW calls on one key lose updates.",
        "gt_rmw_concurrent.cc",
        [
            (
                """        Shard& s = shard_of(key);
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
        enforce_budget();""",
                """        Shard& s = shard_of(key);
        GenValue cur;
        {
            std::lock_guard<std::mutex> lk(s.mu);
            auto it = s.items.find(key);
            if (it == s.items.end()) {
                put(s, key, mod_data, static_cast<uint32_t>(mod_size));
                return;
            }
            copy_out(s, key, it->second, cur);
        }
        // Apply the modification outside the shard lock; only the copy and
        // the store need it.
        add_counter(cur, mod_data, mod_size);
        {
            std::lock_guard<std::mutex> lk(s.mu);
            put(s, key, cur.data, cur.size);
        }
        enforce_budget();""",
            )
        ],
    ),
    "cold_overwrite": (
        "Overwriting a spilled value with a larger one corrupts other spilled values.",
        "gt_cold_overwrite.cc",
        [
            (
                """        auto [it, fresh] = s.items.try_emplace(key);
        Item& item = it->second;
        if (!fresh) drop(s, item);""",
                """        auto [it, fresh] = s.items.try_emplace(key);
        Item& item = it->second;
        if (!fresh && !item.resident) {
            // Rewrite a spilled value where it is, so overwrites do not grow
            // the spill file.
            if (size) pwrite_full(spill_fd_, data, size, item.spill_off);
            total_ += size;
            total_ -= item.size;
            item.size = size;
            return;
        }
        if (!fresh) drop(s, item);""",
            )
        ],
    ),
    "delete_leak": (
        "Deleted values stay in memory, so memory grows beyond the budget under churn.",
        "bounded_memory.cc",
        [
            (
                """    std::list<uint64_t> lru;  // front = coldest resident key
};""",
                """    std::list<uint64_t> lru;  // front = coldest resident key
    std::vector<std::vector<uint8_t>> retired;  // released at the next checkpoint
};""",
            ),
            (
                """        if (it == s.items.end()) return false;
        drop(s, it->second);
        s.items.erase(it);
        return true;""",
                """        if (it == s.items.end()) return false;
        drop(s, it->second);
        s.retired.push_back(std::move(it->second.bytes));
        s.items.erase(it);
        return true;""",
            ),
            (
                """        for (size_t i = 0; i < kShards; ++i) locks[i] = std::unique_lock<std::mutex>(shards_[i].mu);
""",
                """        for (size_t i = 0; i < kShards; ++i) locks[i] = std::unique_lock<std::mutex>(shards_[i].mu);
        for (auto& s : shards_) s.retired.clear();
""",
            ),
        ],
    ),
}


def variant(name: str) -> str:
    source = (HERE / "sharded.cc").read_text()
    for old, new in DEFECTS[name][2]:
        if source.count(old) != 1:
            raise ValueError(f"{name}: defect site not found exactly once")
        source = source.replace(old, new)
    return source


def cases() -> dict[str, tuple[str, str, str | None]]:
    """case id -> (source, evaluator label, ground-truth test or None)."""
    out: dict[str, tuple[str, str, str | None]] = {
        "correct_sharded": (
            (HERE / "sharded.cc").read_text(),
            "independent correct store",
            None,
        ),
        "correct_slab": (
            (HERE / "slab.cc").read_text(),
            "independent correct store",
            None,
        ),
    }
    for name, (contract, test, _) in DEFECTS.items():
        out["defect_" + name] = (variant(name), contract, test)
    return out
