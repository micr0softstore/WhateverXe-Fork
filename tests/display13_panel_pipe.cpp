// Contract: Display13PanelPipe::select, the opt-in (-wex-panel-anypipe) request
// rewrite for the built-in panel's display path (kern_display13_panel_pipe.hpp).
//
// Basis: the donor's allocateDisplayPathResources requests pipe 0 for framebuffer 0
// on a controller with +0xE55 set, and addDisplayPath(pipe) has no fallback. When
// the firmware lit only an external display on pipe A (boot pipe +0xD58 == 0, that
// framebuffer is the boot display), the panel's request fails. Observed on a
// ThinkPad X1 Yoga Gen 7 (ADL-P) booted with HDMI connected: "FB0: Display path
// resource allocation failed for single-link".
//
// Tested path: the pure selector. Only the exact conflict becomes "any pipe".
// Counterexamples: FB0 as the boot display (normal boot), another framebuffer, a
// non-zero or "any" request, a joined (pipe joiner) framebuffer, a controller
// without the fixed-panel flag, and a boot pipe other than A or none keep their
// request. The native allocation, modeset of the panel on another pipe and the
// boot argument gate are boundaries; hardware behaviour of the panel on pipe B is
// not established here.
#include "kern_display13_panel_pipe.hpp"
#include <cassert>
#include <cstdio>

int main() {
	using namespace Display13PanelPipe;
	const Request conflict {0,0,false,false,true,0};
	assert(select(conflict)==AnyPipe);
	unsigned kept=0;
	auto keep=[&](Request r) {assert(select(r)==r.pipe);++kept;};
	{auto r=conflict;r.bootDisplay=true;keep(r);}        // normal boot: FB0 is the boot display on its boot pipe
	{auto r=conflict;r.framebuffer=1;keep(r);}           // other framebuffers
	{auto r=conflict;r.framebuffer=2;keep(r);}
	{auto r=conflict;r.pipe=1;keep(r);}                  // not the fixed pipe-0 request
	{auto r=conflict;r.pipe=AnyPipe;keep(r);}
	{auto r=conflict;r.joined=true;keep(r);}             // pipe joiner refuses fixed pipes natively
	{auto r=conflict;r.fixedPanelPipe=false;keep(r);}    // controller without the panel rule
	{auto r=conflict;r.bootPipe=1;keep(r);}              // firmware display on another pipe: A is free
	{auto r=conflict;r.bootPipe=2;keep(r);}
	{auto r=conflict;r.bootPipe=AnyPipe;keep(r);}        // no firmware boot display
	printf("panel pipe: conflict rewritten to any pipe; %u non-conflicts unchanged\n",kept);
}
