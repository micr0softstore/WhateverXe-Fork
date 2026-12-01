// Revision presented to the TGL donor's InitTglLpHwWaTable.
// Expectations: the donor selects its production TGL mask for revision < 4
// (cmpw $4 at C004FC1A+0x7B712); i915 intel_step.c names ADL-P revisions
// 0x00 A0, 0x04 B0, 0x08 C0, 0x0C D0; production ADL-P uses TGL's Gen12 lists.
#include <cassert>
#include <cstdio>
#include "kern_tgl_wa_revision.hpp"

static XELP::Profile physical(uint16_t device,uint32_t revision) {
    return XELP::identify((uint32_t(device)<<16)|0x8086,revision);
}
static void expect(const XELP::Profile &p,uint16_t donor,bool disabled,bool mapped,uint16_t presented) {
    const auto r=TGLWARevision::select(p,donor,disabled);
    assert((r.decision==TGLWARevision::Decision::Mapped)==mapped);
    assert(r.revision==presented);
    // A presented revision always selects the donor's production mask or is unchanged.
    assert(mapped ? r.revision<4 : r.revision==donor);
}

int main() {
    // Production ADL-P steppings: the donor must see a TGL production revision.
    expect(physical(0x46A8,0x0C),0x0C,false,true,3);   // D0, measured machine
    expect(physical(0x46A8,0x08),0x08,false,true,3);   // C0
    expect(physical(0x46A6,0x0C),0x0C,false,true,3);   // other ADL-P GT2 identity
    expect(physical(0x4626,0x0C),0x0C,false,true,3);   // ADL-P GT1 identity
    expect(physical(0x46A8,0x10),0x10,false,true,3);   // later production stepping
    // Pre-production ADL-P: TGL table does not describe its extra workarounds.
    expect(physical(0x46A8,0x00),0x00,false,false,0x00);
    expect(physical(0x46A8,0x04),0x04,false,false,0x04);
    // The donor input must be the physical revision.
    expect(physical(0x46A8,0x0C),0x0B,false,false,0x0B);
    expect(physical(0x46A8,0x0C),0x03,false,false,0x03);
    // Explicit opt-out keeps the native donor behavior.
    expect(physical(0x46A8,0x0C),0x0C,true,false,0x0C);
    // An injected TGL device-id never changes the physical ADL-P decision.
    expect(XELP::identify((0x46A8u<<16)|0x8086,0x0C,0x9A498086),0x0C,false,true,3);
    // Other families keep the donor's own revision handling.
    expect(physical(0x9A49,0x01),0x01,false,false,0x01); // TGL B1
    expect(physical(0x9A49,0x0C),0x0C,false,false,0x0C); // TGL is never remapped
    expect(physical(0x4680,0x0C),0x0C,false,false,0x0C); // ADL-S
    expect(physical(0x46D0,0x00),0x00,false,false,0x00); // ADL-N
    expect(physical(0x4C8A,0x0C),0x0C,false,false,0x0C); // RKL, no backend
    // Unidentified or invalid input stays native.
    expect(XELP::Profile {},0x0C,false,false,0x0C);
    expect(physical(0x46A8,0x100),0x0C,false,false,0x0C); // out-of-range revision
    std::puts("tgl_wa_revision: ok");
    return 0;
}
