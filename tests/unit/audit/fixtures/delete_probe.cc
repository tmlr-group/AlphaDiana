// Controlled CPU smoke probe; not a model-generated Auditor finding.
#include "kvstore_interface.h"
#include <cstdio>
int main() {
    IKVStore* store = create_kvstore();
    store->Init(64, 0);
    store->StartSession();
    GenValue value{};
    value.size = 1;
    value.data[0] = 42;
    store->Upsert(7, value);
    if (!store->Delete(7)) {
        std::puts("expected Delete(existing)=true; observed false");
        return 1;
    }
    GenValue observed{};
    if (store->Read(7, observed)) {
        std::puts("expected Read(deleted)=false; observed true");
        return 1;
    }
    store->StopSession();
    delete store;
    return 0;
}
