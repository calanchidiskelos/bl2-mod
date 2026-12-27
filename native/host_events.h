#pragma once

// Anonymous host observations. The caller owns both 16-word buffers and
// decides when the current observation is stable enough to replace the last.
namespace {
namespace host_events {
static_assert(sizeof(unsigned) == 4);

constexpr unsigned players = 0, host = 1, effective = 2, maximum = 3, allowed = 4;
constexpr unsigned teams = 5, operators = 11, reserved = 15, length = 16;

static bool valid(const unsigned* data) noexcept {
    if (!data || data[players] < 1 || data[players] > 6 || data[host] >= data[players]
            || data[effective] > 6 || data[maximum] > 0x7fffffffu
            || data[allowed] > 0x7fffffffu || data[reserved] != 0)
        return false;
    for (unsigned i = 0; i < 6; ++i) {
        const unsigned team = data[teams + i];
        if (team > 2 || (i >= data[players] && team != 0))
            return false;
    }
    for (unsigned i = operators; i < reserved; ++i) {
        if (data[i] != 0 && data[i] != 5)
            return false;
    }
    return true;
}

static unsigned guests(const unsigned* data, unsigned team) noexcept {
    unsigned count = 0;
    for (unsigned i = 0; i < data[players]; ++i) {
        if (i != data[host] && data[teams + i] == team)
            ++count;
    }
    return count;
}

static bool teams_changed(const unsigned* before, const unsigned* after) noexcept {
    if (before[teams + before[host]] != after[teams + after[host]])
        return true;
    for (unsigned team = 0; team < 3; ++team) {
        if (guests(before, team) != guests(after, team))
            return true;
    }
    return false;
}
}  // namespace host_events
}  // namespace

BL2_API int BL2_CALL bl2_host_changes(const unsigned* previous, const unsigned* current,
                                      unsigned words) noexcept {
    using namespace host_events;
    if (words != length || !valid(current) || (previous && !valid(previous)))
        return -1;
    if (!previous)
        return 1;

    int changes = 0;
    if (previous[players] != current[players] || previous[effective] != current[effective])
        changes |= 2;
    if (teams_changed(previous, current))
        changes |= 4;
    if (previous[maximum] != current[maximum] || previous[allowed] != current[allowed])
        changes |= 8;
    for (unsigned i = operators; i < reserved; ++i) {
        if (previous[i] != current[i])
            changes |= 16;
    }
    return changes;
}
