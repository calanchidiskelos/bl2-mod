// BL2 Mod rule engine, ABI 1. Each call describes a single snapshot.
// No engine handles, process access, retained settings or runtime dependencies.
#if defined(_WIN32)
#define BL2_API extern "C" __declspec(dllexport)
#define BL2_CALL __cdecl
#else
#define BL2_API extern "C" __attribute__((visibility("default")))
#define BL2_CALL
#endif

static_assert(sizeof(unsigned) == 4 && sizeof(int) == 4);

namespace {
constexpr unsigned coop = 1u;
constexpr unsigned loot = 2u;
constexpr unsigned damage = 4u;
constexpr int invalid = -1;

constexpr bool valid_mask(unsigned enabled) noexcept {
    return (enabled & ~(coop | loot | damage)) == 0;
}

constexpr bool valid_party(unsigned enabled, unsigned players) noexcept {
    return valid_mask(enabled) && players >= 1 && players <= ((enabled & coop) ? 6u : 4u);
}
}

BL2_API unsigned BL2_CALL bl2_core_abi() noexcept {
    return 1u;
}

// Validate a complete module set. The caller owns the mask for each session.
BL2_API int BL2_CALL bl2_module_set(unsigned enabled) noexcept {
    return valid_mask(enabled) ? static_cast<int>(enabled) : invalid;
}

// Return a row in Enemy_Damage_PerPlayerPerPlaythroughByChampion. Read the
// multiplier from the game's table so changes to its values are preserved.
BL2_API int BL2_CALL bl2_enemy_damage_slot(unsigned enabled, unsigned players,
                                          unsigned playthrough, unsigned elite) noexcept {
    if (!valid_party(enabled, players) || playthrough < 1 || playthrough > 2 || elite > 1)
        return invalid;
    if (players > 4) {
        if (!(enabled & damage))
            return invalid;
        players = 4;
    }
    return static_cast<int>((playthrough - 1) * 8 + elite * 4 + players - 1);
}

// Fixed party-independent factor. The caller checks mission exclusions.
BL2_API int BL2_CALL bl2_loot_factor(unsigned enabled, unsigned players) noexcept {
    if (!valid_party(enabled, players))
        return invalid;
    return (enabled & loot) ? 2 : 1;
}

// Dedicated hosting policy. Role 0 is a guest in the main team, 1 is the host,
// 2 is the fifth guest, grouped with the host. Team 1 belongs to the AI.
BL2_API int BL2_CALL bl2_team_slot(unsigned enabled, unsigned players, unsigned role) noexcept {
    if (!valid_party(enabled, players) || role > 2 || (role == 2 && players != 6))
        return invalid;
    return (enabled & coop) && role ? 2 : 0;
}

// Maximum health and reference health must be positive and in the same units.
// Guard each subtraction to avoid overflow even at the 32-bit boundary.
BL2_API int BL2_CALL bl2_health_tier(unsigned enabled, unsigned health, unsigned baseline) noexcept {
    if (!valid_mask(enabled) || !health || !baseline)
        return invalid;
    if (!(enabled & loot) || health < baseline || health - baseline < baseline)
        return 0;
    return health - baseline - baseline >= baseline ? 2 : 1;
}
