#ifndef kern_metal_counter_fix_hpp
#define kern_metal_counter_fix_hpp
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// AppleIntelTGLGraphicsMTLDriver 16.0.32 (WhateverXe Graphics 0.4.5, Tahoe):
// -[MTLIGAccelCounterSet initWith:counters:structType:] stores the counters array
// it is given without retaining it, and -[MTLIGAccelDevice counterSets] passes it
// an autoreleased +[NSArray arrayWithObjects:count:]. Once the pool drains, the
// counter set holds a freed array: MoltenVK creating a timestamp query pool
// (vkCreateQueryPool, VK_QUERY_TYPE_TIMESTAMP; e.g. Minecraft's Vulkan backend)
// reaches MTLIGCounterSampleBuffer::Init -> [counterSet counters] ->
// objc_getProperty -> objc_retain on freed memory and crashes (SIGSEGV).
//
// The missing retain does not fit in place. Report no counter sets instead, as a
// device without counter sampling does: -[MTLIGAccelDevice counterSets] returns
// nil (xor eax,eax; ret). MoltenVK then uses its non-GPU-counter timestamp path.
//
// Applied to the page in memory after its code signature was validated, only when
// 48 exact bytes of this driver version are at the page offset. The file on disk
// and its signature are untouched.
namespace MetalCounterFix {
constexpr size_t PageSize=4096;
constexpr size_t PageOffset=0x86D; // -[MTLIGAccelDevice counterSets] at 0x2686D
constexpr uint8_t Original[48] {
	0x55,0x48,0x89,0xE5,0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x53,0x48,0x81,0xEC,
	0xB8,0x00,0x00,0x00,0x48,0x8B,0x05,0x48,0x9B,0x45,0x00,0x48,0x8B,0x00,0x48,0x89,
	0x45,0xD0,0x48,0x8B,0x3D,0x6A,0x2E,0x47,0x00,0xE8,0x9F,0x80,0x07,0x00,0x48,0x8B};
constexpr uint8_t Patch[3] {0x31,0xC0,0xC3}; // xor eax,eax; ret

// True if this page holds the unpatched function (it may then be patched).
inline bool matches(const uint8_t *page) {
	return page && !memcmp(page+PageOffset,Original,sizeof(Original));
}
// Apply to a writable copy of a page; returns true if it was patched.
inline bool apply(uint8_t *page) {
	if (!matches(page)) return false;
	memcpy(page+PageOffset,Patch,sizeof(Patch));
	return true;
}
static_assert(PageOffset+sizeof(Original)<=PageSize,"pattern inside one page");
}
#endif
