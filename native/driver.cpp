// BL2 Mod event routing ABI 1. No external SDK, runtime, or global mutable state.
// A session lives in a fixed array owned by the caller. Only integer tokens cross
// the ABI. Python owns callback lifetimes and game objects throughout dispatch.
#define BL2_API extern "C" __declspec(dllexport)
#define BL2_CALL __cdecl
static_assert(sizeof(unsigned) == 4 && sizeof(int) == 4);
#include "host_events.h"

namespace {
using Word = unsigned;
constexpr Word magic = 0x424c3201u;
constexpr Word slots = 96, header = 2, width = 3;
constexpr Word words = header + slots * width;
constexpr int invalid = -1;

bool valid(const Word* s, Word size) noexcept {
    return s && size == words && s[0] == magic;
}

void clear(Word* s) noexcept {
    // Volatile so a freestanding build does not depend on a CRT memset.
    volatile Word* p = s;
    for (Word i = 0; i < words; ++i) p[i] = 0;
}
}

BL2_API Word BL2_CALL bl2_driver_abi() noexcept { return 1; }
BL2_API Word BL2_CALL bl2_driver_words() noexcept { return words; }

BL2_API int BL2_CALL bl2_open(Word* s, Word size) noexcept {
    if (!s || size != words || s[0] != 0) return invalid;
    clear(s);
    s[0] = magic;
    return 0;
}

BL2_API int BL2_CALL bl2_close(Word* s, Word size) noexcept {
    if (!valid(s, size)) return invalid;
    clear(s);
    return 0;
}

// Topic zero is reserved. Phase 0=before, 1=after, 2=finally, 3=command.
// Monotonic handles prevent a registration made inside a handler from receiving
// an in-flight event. No callback pointers or actor addresses are stored.
BL2_API int BL2_CALL bl2_listen(Word* s, Word size, Word topic, Word phase) noexcept {
    if (!valid(s, size) || !topic || phase > 3 || s[1] >= 0x7fffffffu) return invalid;
    Word empty = words;
    for (Word i = header; i < words; i += width) {
        if (!s[i] && empty == words) empty = i;
        if (phase == 3 && s[i] == topic && s[i+1] == phase) return 0;
    }
    if (empty == words) return invalid;
    s[empty] = topic;
    s[empty+1] = phase;
    s[empty+2] = ++s[1];
    return static_cast<int>(s[1]);
}

BL2_API int BL2_CALL bl2_forget(Word* s, Word size, Word ticket) noexcept {
    if (!valid(s, size) || !ticket) return invalid;
    for (Word i = header; i < words; i += width) {
        if (s[i+2] == ticket) {
            s[i] = s[i+1] = s[i+2] = 0;
            return 1;
        }
    }
    return 0;
}

BL2_API int BL2_CALL bl2_routes(const Word* s, Word size, Word topic, Word phase,
                                Word* tickets, Word capacity) noexcept {
    if (!valid(s, size) || !topic || phase > 3 || !tickets || capacity != slots)
        return invalid;
    Word count = 0;
    for (Word i = header; i < words; i += width) {
        if (s[i] != topic || s[i+1] != phase) continue;
        // Preserve subscription order even when a freed slot has been reused.
        Word j = count++;
        while (j && tickets[j-1] > s[i+2]) {
            tickets[j] = tickets[j-1];
            --j;
        }
        tickets[j] = s[i+2];
    }
    return static_cast<int>(count);
}
