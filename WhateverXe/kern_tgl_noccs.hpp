#ifndef kern_tgl_noccs_hpp
#define kern_tgl_noccs_hpp
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// -wex-noccs (opt-in): keep compute off the Compute Command Streamer.
// The donor Info.plist sets EnableMultiContext=1. TGL PRM Vol 14 "Dual Context -
// Invalidate hang" requires that CCS and RCS never run in parallel, and i915 never
// uses the CCS on Gen12 LP. Renaming the donor's only lookup of the key makes
// populateAccelConfig read its code default 0 ("Multi-Context (Compute Command
// Streamer) Disabled!"). Port of skmaiti2050 f2d016b+bd5940e via
// jkbuha/WhateverXe-contrib a4bf7e5 (b00t0x/WhateverXe#163, #171).
namespace TGLNoCCS {
constexpr uint8_t key[]="EnableMultiContext";
constexpr uint8_t renamed[]="EnableMultiContexX";
static_assert(sizeof(key)==sizeof(renamed),"the rename keeps the string length");

// The NUL-terminated key, matched by content. Returns its only occurrence, or
// nullptr when it is absent or occurs more than once (ambiguous: patch nothing).
// count reports the occurrences seen.
inline const uint8_t *uniqueKey(const uint8_t *image,size_t size,uint32_t &count) {
	count=0;const uint8_t *site=nullptr;
	if (!image || size<sizeof(key)) return nullptr;
	for (size_t i=0;i<=size-sizeof(key);++i)
		if (image[i]==key[0] && !memcmp(image+i,key,sizeof(key))) {++count;site=image+i;}
	return count==1 ? site : nullptr;
}
}
#endif
