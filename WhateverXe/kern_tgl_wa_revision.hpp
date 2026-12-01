// Revision presented to the TGL donor's InitTglLpHwWaTable.
//
// The donor (AppleIntelTGLGraphics, C004FC1A) selects its 56-bit hardware
// workaround mask from the PCI revision: below 4 (TGL A0/B1/C0) it uses the
// production set, otherwise a reduced set for an unknown later TGL stepping.
// An Alder Lake revision is not a TGL stepping, so ADL-P C0 (0x08) and D0
// (0x0C) would fall into the reduced set and lose 13 workaround bits.
//
// Linux v6.12 intel_workarounds.c applies the same Gen12 workaround lists to
// production ADL-P as to production TGL (no ADL-P stepping-gated entries), and
// Mesa's workaround database adds no ADL-only render workaround. Production
// ADL-P therefore maps to the TGL production revision. Pre-production ADL-P
// (A0 0x00, B0 0x04 per i915 intel_step.c) needs workarounds that the TGL
// table does not describe; it and every other family keep the native value.
#ifndef KERN_TGL_WA_REVISION_HPP
#define KERN_TGL_WA_REVISION_HPP
#include <stdint.h>
#include "kern_xelp_platform.hpp"

namespace TGLWARevision {
// Highest revision the donor treats as a production TGL stepping (C0).
constexpr uint16_t ProductionTGL = 3;
// First production ADL-P stepping (C0).
constexpr uint32_t FirstProductionADLP = 0x08;

enum class Decision : uint8_t { Native, Mapped };
struct Result { Decision decision; uint16_t revision; };

// donorRevision: the value the donor passes (IntelAccelerator+0x1110).
// The donor value must equal the physical revision; any disagreement means the
// input is not the identity this rule was derived for, so it stays native.
inline Result select(const XELP::Profile &profile,uint16_t donorRevision,bool disabled) {
    const Result native {Decision::Native,donorRevision};
    // Only ADL-P identities carry the ADLPMobile backend (kern_xelp_devices.hpp).
    if(disabled || !profile.admitted() ||
       profile.gt!=XELP::GT::ADLPMobile || profile.revision!=donorRevision ||
       profile.revision<FirstProductionADLP)
        return native;
    return {Decision::Mapped,ProductionTGL};
}
} // namespace TGLWARevision
#endif
