#ifndef kern_display13_panel_pipe_hpp
#define kern_display13_panel_pipe_hpp
#include <stdint.h>

// Built-in panel when the firmware lit only an external display.
//
// Donor (AppleIntelTGLGraphicsFramebuffer, Tahoe): setupBootDisplay stores the
// firmware's active pipe as the controller boot pipe (+0xD58, probeBootPipe) and
// marks that framebuffer as the boot display (+0x44DE). allocateDisplayPath-
// Resources then requests that boot pipe for the boot display, "any" (0xFFFF)
// for other framebuffers, except framebuffer 0 on a controller with +0xE55 set,
// which always requests pipe 0. addDisplayPath(pipe) uses allocatePath(pipe) for
// a fixed pipe and has no fallback.
//
// A Mac's firmware always lights the built-in panel on pipe A, so that rule never
// conflicts there. A ThinkPad booted with HDMI connected lights only HDMI, on
// pipe A: the HDMI framebuffer becomes the boot display on pipe 0, framebuffer 0
// (the panel) then requests the occupied pipe 0 and gets no path ("FB0: Display
// path resource allocation failed for single-link"), so macOS never sees it.
//
// Opt-in (-wex-panel-anypipe): in exactly that case, request any free pipe for
// framebuffer 0 instead. Gen12 display can drive DDI A from any transcoder.
namespace Display13PanelPipe {
constexpr uint32_t AnyPipe=0xFFFF;
struct Request {
	uint32_t pipe;          // addDisplayPath argument
	uint32_t framebuffer;   // fb+0x1DC
	bool bootDisplay;       // fb+0x44DE
	bool joined;            // fb+0x1E9 (pipe joiner: fixed pipes are refused natively)
	bool fixedPanelPipe;    // controller+0xE55
	uint32_t bootPipe;      // controller+0xD58 (0xFFFF: no firmware boot display)
};
inline uint32_t select(const Request &r) {
	if (r.pipe==0 && r.framebuffer==0 && !r.bootDisplay && !r.joined && r.fixedPanelPipe && r.bootPipe==0)
		return AnyPipe;
	return r.pipe;
}
}
#endif
