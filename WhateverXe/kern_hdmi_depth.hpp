#ifndef kern_hdmi_depth_hpp
#define kern_hdmi_depth_hpp
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// HDMI (TMDS) colour depth on the donor framebuffer.
//
// The display policy hands each port an AGDCDPLinkConfig_t through
// AppleIntelPort::setLinkConfig (copied to port+0x558..0x573, valid flag at
// port+0x116). allocateDisplayPathResources derives the path's colour depth
// from its flags word (+0x18): bit 1 selects 10 bits per component (IOGraphics
// code 4), else bit 0 selects 8 (code 2). That code becomes both the current and
// the only supported controller depth ('\0dpd' / '\0grc') and the transcoder bpc.
//
// The donor's TMDS clock path (LightUpTMDS, link configuration) clocks the PLL at
// the pixel clock regardless of depth. HDMI deep colour needs a TMDS clock of
// 1.25x the pixel clock at 10 bpc (HDMI 1.4b 6.7.2, Linux intel_hdmi.c
// hdmi_port_clock()). Observed: a 4K30 TV got a 10 bpc transcoder with the PLL at
// 297 MHz (pixel clock) and showed garbled colours; an 8 bpc 1080p monitor works.
// So for a TMDS port, ask for 8 bits per component instead of 10. 8 bpc is the
// HDMI baseline every sink accepts; planes keep their format.
namespace HDMIDepth {
struct Entry {const char *symbol;uint32_t offset;uint8_t prefix[24];};
static constexpr Entry entry={"__ZN14AppleIntelPort13setLinkConfigEP18AGDCDPLinkConfig_t",0x1b51c,
	{0x55,0x48,0x89,0xe5,0x53,0x50,0x48,0x89,0xfb,0x48,0xff,0x05,0x0c,0xae,0x0b,0x00,0x48,0x85,0xf6,0x74,0x2d,0x8b,0x46,0x18}};
static constexpr size_t MinimumImage=0x1b51c+24;
constexpr size_t ConfigBytes=0x1c,FlagsOffset=0x18;
constexpr uint32_t Bits8=1,Bits10=2;
// Flags for a TMDS port: a 10-bit request becomes the 8-bit one. Other bits stay.
constexpr uint32_t clamp(uint32_t flags) {return flags&Bits10 ? (flags&~Bits10)|Bits8 : flags;}
inline bool matches(const uint8_t *image,size_t size) {
	return image && size>=MinimumImage && !memcmp(image+entry.offset,entry.prefix,sizeof(entry.prefix));
}
}
#endif
