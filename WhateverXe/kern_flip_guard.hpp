#ifndef kern_flip_guard_hpp
#define kern_flip_guard_hpp
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// Flip on a framebuffer without a display path.
//
// AppleIntelFramebuffer::PerformFlipTransaction first calls logFBState (flip-state
// bookkeeping) and only then checks that the framebuffer is online (fb+0x1E0) and
// returns kIOReturnUnsupported otherwise; its later path accesses use the path count.
// logFBState itself selects the first path slot (fb+0x3FD8 == -1 ? fb+0x49F0 :
// fb+0x4A08) and reads its pipe (+0x3640) without a null check. A flip that reaches
// a framebuffer whose path was just freed (a disconnect racing WindowServer, e.g. the
// boot-time HDMI replug of kern_panel_replug.hpp) panicked there: page fault at
// CR2 0x3640 in logFBState+0x17E, called from PerformFlipTransaction (observed with
// HDMI connected at boot). Skip logFBState for an empty slot; the native online
// check that follows rejects the flip as before.
namespace FlipGuard {
struct Entry {const char *symbol;uint32_t offset;uint8_t prefix[24];};
static constexpr Entry entry={"__ZN21AppleIntelFramebuffer10logFBStateEP30IOAccelDisplayPipeTransaction2P19FlipTransactionArgs",0x39fba,
	{0x55,0x48,0x89,0xe5,0x41,0x56,0x53,0x48,0x89,0xfb,0x48,0xff,0x05,0x45,0x1a,0x0a,0x00,0x8b,0x87,0x70,0x4a,0x00,0x00,0xff}};
// The native slot selection that dereferences the path (0x3A105..0x3A13E).
constexpr uint32_t SlotCode=0x3a105;
static constexpr uint8_t slotCode[]={0x8b,0x93,0xd8,0x3f,0x00,0x00,0x83,0xfa,0xff,0x74,0x17,0x48,0xff,0x05,0x41,0xef,0x09,0x00,
	0x48,0xff,0x05,0xb2,0x1d,0x0a,0x00,0x48,0x8d,0xbb,0x08,0x4a,0x00,0x00,0xeb,0x0e,0x48,0xff,0x05,0xaa,0x1d,0x0a,0x00,
	0x48,0x8d,0xbb,0xf0,0x49,0x00,0x00,0x48,0x8b,0x3f,0x8b,0xbf,0x40,0x36,0x00,0x00};
constexpr size_t JoinedIndex=0x3FD8,SinglePath=0x49F0,JoinedPath=0x4A08;
static constexpr size_t MinimumImage=SlotCode+sizeof(slotCode);
// The path pointer logFBState dereferences, as the native code selects it.
inline const void *selectedPath(const void *fb) {
	int32_t index;memcpy(&index,static_cast<const uint8_t *>(fb)+JoinedIndex,sizeof(index));
	const void *path;memcpy(&path,static_cast<const uint8_t *>(fb)+(index==-1 ? SinglePath : JoinedPath),sizeof(path));
	return path;
}
inline bool matches(const uint8_t *image,size_t size) {
	return image && size>=MinimumImage && !memcmp(image+entry.offset,entry.prefix,sizeof(entry.prefix)) &&
		!memcmp(image+SlotCode,slotCode,sizeof(slotCode));
}
}
#endif
