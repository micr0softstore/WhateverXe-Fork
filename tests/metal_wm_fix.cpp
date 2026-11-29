// Contract: MetalWMFix::matches/apply (kern_metal_wm_fix.hpp), the in-memory page
// patch that makes IGAccelRenderCommandEncoder::setPipelineState always emit the
// pipeline's 3DSTATE_WM in AppleIntelTGLGraphicsMTLDriver 16.0.32.
//
// Basis: a decoded Metal batch (Minecraft Vulkan replay through MoltenVK) emitted
// 3DSTATE_WM with Barycentric Interpolation Mode 0 for vkCmdClearAttachments'
// helper pass and omitted it in the following render passes of the same command
// buffer, whose fragment shaders need interpolated inputs. Their output was
// corrupt; with this patch the same frames were bit-identical to a renderer that
// avoids mode-0 pipelines. Re-emitting a two-dword state packet is always valid.
//
// Independent expectations (from the x86 encoding, not from the header constants):
// the replaced byte is a jne rel8 opcode with its displacement kept; the resulting
// jmp lands on the native path that reloads the pipeline's WM qword from +0x1380
// (mov rcx,[r15+0x1380]) and stores it; the compared operand is the same load.
// Counterexamples: the pattern at another offset, a single changed byte anywhere
// in the 48-byte pattern, an already patched page and a null page are not patched;
// a patched page differs in exactly one byte.
// Boundaries: the cs_validate_range/cs_validate_page routes, kernel write enabling,
// GPU execution and the real driver binary (which contains the pattern once, at
// file offset 0x5FF9D) are not exercised here.
#include "kern_metal_wm_fix.hpp"
#include <cassert>
#include <cstdio>
#include <vector>

using namespace MetalWMFix;

static std::vector<uint8_t> page(size_t at) {
	std::vector<uint8_t> p(PageSize);
	for (size_t i=0;i<PageSize;++i) p[i]=static_cast<uint8_t>(i*13+5);
	memcpy(p.data()+at,Original,sizeof(Original));
	return p;
}

int main() {
	// Encoding facts, stated independently of PatchOffset/Patch.
	const uint8_t movPipelineWM[7] {0x49,0x8B,0x8F,0x80,0x13,0x00,0x00}; // mov rcx,[r15+0x1380]
	const uint8_t cmpShadow[3] {0x48,0x3B,0x08};                         // cmp rcx,[rax]
	const size_t cmpAt=0x13, branchAt=0x16, storeAt=0x1E;                // within Original
	assert(PageOffset==(0x5FF9DU&0xFFFU));                                // file offset of the block
	assert(PatchOffset==branchAt && Patch[0]==0xEB);
	assert(!memcmp(Original+0x0C,movPipelineWM,sizeof(movPipelineWM)));
	assert(!memcmp(Original+cmpAt,cmpShadow,sizeof(cmpShadow)));
	assert(Original[branchAt]==0x75);                                     // jne rel8
	assert(branchAt+2+Original[branchAt+1]==storeAt);                     // its target
	assert(!memcmp(Original+storeAt,movPipelineWM,sizeof(movPipelineWM)));
	assert(Original[storeAt+7]==0x48 && Original[storeAt+8]==0x89 && Original[storeAt+9]==0x08); // mov [rax],rcx

	{
		auto p=page(PageOffset);const auto before=p;
		assert(matches(p.data()) && apply(p.data()));
		size_t changed=0;
		for (size_t i=0;i<PageSize;++i) if (p[i]!=before[i]) {
			++changed;
			assert(i==PageOffset+branchAt && p[i]==0xEB);                 // jmp rel8
		}
		assert(changed==1);
		assert(p[PageOffset+branchAt+1]==before[PageOffset+branchAt+1]); // displacement kept
		assert(!matches(p.data()) && !apply(p.data()));                  // no second write
	}
	{
		auto p=page(PageOffset-1);const auto before=p;
		assert(!apply(p.data()) && p==before);
	}
	for (size_t i=0;i<sizeof(Original);++i) {
		auto p=page(PageOffset);p[PageOffset+i]^=0x01;const auto before=p;
		assert(!apply(p.data()) && p==before);
	}
	assert(!matches(nullptr) && !apply(nullptr));
	puts("metal WM fix: compare-skip jne becomes jmp to the native WM store; other pages and bytes untouched");
}
