#ifndef kern_panel_replug_hpp
#define kern_panel_replug_hpp
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// Built-in panel after a firmware boot on an external display, part 1: free pipe A.
//
// With HDMI connected at power-on the firmware lights only HDMI, on transcoder A.
// The donor's setupBootDisplay (probeBootPipe reads TRANS_DDI_FUNC_CTL A..C) sees an
// enabled pipe that does not drive DDI A, makes framebuffer 1 the boot display and
// its allocateDisplayPathResources adopts boot pipe 0 for HDMI. The built-in panel
// can only use pipe 0 (framebuffer 0 on a controller with +0xE55 set requests
// allocatePath(0), which has no fallback), so it gets no path, and a lid
// close/open fails the same way while HDMI holds pipe 0.
//
// A physical HDMI unplug/replug fixes it with native code only: the disconnect
// frees the adopted path, and the reconnect allocates through allocatePath(),
// which skips pipe 0 when a built-in port exists. Do that replug once: report
// HPD low for the HDMI port and run the donor's hot-plug handler with the
// arguments of its own interrupt handler, wait for the native disconnect, then
// restore HPD and run the handler again. Part 2 (kern_xe.cpp) is the lid-open
// probe of framebuffer 0.
//
// Basis for the hot-plug arguments: the donor's SWInterruptHandler calls
// invokeHotplugHandler(1, 1) for DDI B, the HDMI DDI observed holding pipe 0.
// Other DDIs use other port modes and are left to the lid probe alone.
namespace PanelReplug {
struct Entry {const char *symbol;uint32_t offset;uint8_t prefix[24];};
enum Index {HPDLow,Hotplug};
static constexpr Entry entries[]={
 {"__ZN14AppleIntelPort8isHPDLowEv",0x1b368,
  {0x55,0x48,0x89,0xe5,0x41,0x57,0x41,0x56,0x53,0x48,0x83,0xec,0x18,0x48,0xff,0x05,0x44,0xaf,0x0b,0x00,0x49,0x89,0xfe,0x48}},
 {"__ZN31AppleIntelFramebufferController20invokeHotplugHandlerEjN14AppleIntelPort8PortModeE",0x748d4,
  {0x55,0x48,0x89,0xe5,0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x53,0x48,0x83,0xec,0x28,0x89,0xd3,0x41,0x89,0xf4,0x49,0x89}},
};
static constexpr size_t MinimumImage=0x748d4+24;

// The native interrupt handler's port mode for a DDI, or 0 when not replugged.
constexpr uint32_t nativeMode(uint32_t ddi) {return ddi==1 ? 1 : 0;}

// The display that holds boot pipe 0 and keeps the panel from getting it.
struct Holder {
	bool present;      // a framebuffer other than 0 adopted the boot display
	uint32_t ddi;      // its port's DDI (port+0x120)
	bool bootDisplay;  // fb+0x44DE still set: the adopted path was never freed
	uint32_t paths;    // fb+0x49E8
};
// Replug only the exact conflict: panel without a path, fixed-panel controller
// whose boot pipe is 0, held by an adopted boot display on a supported DDI.
constexpr bool eligible(uint32_t panelPaths,bool builtInController,uint32_t bootPipe,const Holder &h) {
	return !panelPaths && builtInController && bootPipe==0 && h.present &&
		h.bootDisplay && h.paths && nativeMode(h.ddi);
}
// The native disconnect freed the adopted path.
constexpr bool released(const Holder &h) {return !h.bootDisplay && !h.paths;}

enum class Stage : uint32_t {Idle,Unplugged,Replugged};
enum class Action : uint32_t {Probe,Unplug,Wait,Replug};
constexpr uint32_t MaxPolls=4; // one-second polls for the native disconnect (it takes <1 s)
// Next step. Idle or Replugged: unplug if a replug is due, else probe the
// panel. Unplugged: replug once released or after MaxPolls (HPD is never left
// low).
constexpr Action next(Stage stage,bool canReplug,bool freed,uint32_t polls) {
	return stage==Stage::Unplugged ? (freed || polls>=MaxPolls ? Action::Replug : Action::Wait) :
		canReplug ? Action::Unplug : Action::Probe;
}

// Timing, in seconds after framebuffer 0's failed allocation. That failure is
// part of WindowServer's first display setup; a disconnect during that setup
// is reported but the adopted path is not released (observed: released only
// once the setup finished). Start after it, and after a replug that did not
// release the holder retry at the next step (5 s later), at most MaxReplugs
// times. Panel probes follow each replug and run at the checkpoints until it
// has a path.
constexpr uint32_t EarlyDelay=8,MaxReplugs=4,MaxProbes=5;
constexpr uint32_t Checkpoints[]={30,60,120};
constexpr bool replugDue(uint32_t replugs) {return replugs<MaxReplugs;}
// The next checkpoint after elapsed, or 0 when none remains.
constexpr uint32_t nextCheckpoint(uint32_t elapsed) {
	for (auto at : Checkpoints) if (at>elapsed) return at;
	return 0;
}

// Exact entries in a loaded image (address==file offset in this donor).
inline bool matches(const uint8_t *image,size_t size) {
	if (!image || size<MinimumImage) return false;
	for (const auto &e : entries) if (memcmp(image+e.offset,e.prefix,sizeof(e.prefix))) return false;
	return true;
}
}
#endif
