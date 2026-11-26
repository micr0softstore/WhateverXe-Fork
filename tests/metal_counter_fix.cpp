// Contract: MetalCounterFix::matches/apply (kern_metal_counter_fix.hpp), the
// in-memory page patch that makes -[MTLIGAccelDevice counterSets] return nil in
// AppleIntelTGLGraphicsMTLDriver 16.0.32.
//
// Basis: the driver's MTLIGAccelCounterSet keeps an unretained, autoreleased
// counters array; a later [counterSet counters] (MoltenVK timestamp query pool,
// Minecraft's Vulkan backend) retains freed memory and crashes. A device without
// counter sets is valid Metal behaviour and MoltenVK has a fallback.
//
// Tested path: page match and patch on synthetic 4 KiB pages. Counterexamples: the
// pattern at another offset, a single changed byte anywhere in the 48-byte pattern,
// an already patched page and a null page are not patched; a patched page differs
// only in the first three bytes of the function. The kernel routes on
// cs_validate_range/cs_validate_page, kernel write enabling and the real driver
// binary are boundaries (the real binary contains the pattern exactly once).
#include "kern_metal_counter_fix.hpp"
#include <cassert>
#include <cstdio>
#include <vector>

using namespace MetalCounterFix;

static std::vector<uint8_t> page(size_t at) {
	std::vector<uint8_t> p(PageSize);
	for (size_t i=0;i<PageSize;++i) p[i]=static_cast<uint8_t>(i*7+3);
	memcpy(p.data()+at,Original,sizeof(Original));
	return p;
}

int main() {
	{
		auto p=page(PageOffset);const auto before=p;
		assert(matches(p.data()) && apply(p.data()));
		assert(!memcmp(p.data()+PageOffset,Patch,sizeof(Patch)));
		for (size_t i=0;i<PageSize;++i) if (i<PageOffset || i>=PageOffset+sizeof(Patch)) assert(p[i]==before[i]);
		assert(!matches(p.data()) && !apply(p.data())); // already patched: no second write
	}
	{
		auto p=page(PageOffset+1);const auto before=p;
		assert(!apply(p.data()) && p==before);
	}
	for (size_t i=0;i<sizeof(Original);++i) {
		auto p=page(PageOffset);p[PageOffset+i]^=0x01;const auto before=p;
		assert(!apply(p.data()) && p==before);
	}
	assert(!matches(nullptr) && !apply(nullptr));
	puts("metal counter fix: exact page patched once; offset, byte changes, patched and null pages untouched");
}
