#ifndef kern_metal_wm_fix_hpp
#define kern_metal_wm_fix_hpp
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// AppleIntelTGLGraphicsMTLDriver 16.0.32 (WhateverXe Graphics 0.4.5, Tahoe):
// IGAccelRenderCommandEncoder::setPipelineState emits the pipeline's 3DSTATE_WM
// (pipeline commands +0x1380) only when it differs from the encoder's recorded
// value. After a render pass whose pipeline has Barycentric Interpolation Mode 0
// (a fragment function without interpolated inputs, e.g. MoltenVK's
// vkCmdClearAttachments helper), later render passes in the same command buffer
// were observed not to emit 3DSTATE_WM: the hardware keeps barycentric
// interpolation disabled, so later fragment shaders read invalid inputs
// (corrupt GUI text and item icons in Minecraft's Vulkan backend). Ending the
// command buffer after such a pass, or emitting the packet, avoids it.
//
// Emit 3DSTATE_WM whenever a pipeline is set: the comparison's jne (0x5FFB3)
// becomes jmp, which always takes the native store/dirty path at 0x5FFBB. The
// skipped compare only avoided a redundant two-dword packet; the per-encoder
// skip at 0x5FFA0 that precedes it is unchanged.
//
// Applied to the page in memory after its code signature was validated, only when
// 48 exact bytes of this driver version are at the page offset. The file on disk
// and its signature are untouched.
namespace MetalWMFix {
constexpr size_t PageSize=4096;
constexpr size_t PageOffset=0xF9D; // setPipelineState WM compare block at 0x5FF9D
constexpr uint8_t Original[48] {
	0x45,0x84,0xED,0x75,0x32,0x48,0x8B,0x83,0x60,0x1B,0x01,0x00,0x49,0x8B,0x8F,0x80,
	0x13,0x00,0x00,0x48,0x3B,0x08,0x75,0x06,0x80,0x7D,0xD7,0x00,0x74,0x19,0x49,0x8B,
	0x8F,0x80,0x13,0x00,0x00,0x48,0x89,0x08,0xC6,0x40,0x10,0xFF,0x48,0x8B,0x48,0x08};
constexpr size_t PatchOffset=0x16;  // jne rel8 (0x75 0x06) at 0x5FFB3
constexpr uint8_t Patch[1] {0xEB};  // jmp rel8, same displacement

// True if this page holds the unpatched block (it may then be patched).
inline bool matches(const uint8_t *page) {
	return page && !memcmp(page+PageOffset,Original,sizeof(Original));
}
// Apply to a writable copy of a page; returns true if it was patched.
inline bool apply(uint8_t *page) {
	if (!matches(page)) return false;
	memcpy(page+PageOffset+PatchOffset,Patch,sizeof(Patch));
	return true;
}
static_assert(PageOffset+sizeof(Original)<=PageSize,"pattern inside one page");
static_assert(Original[PatchOffset]==0x75 && Original[PatchOffset+1]==0x06,"patch replaces the jne opcode");
}
#endif
