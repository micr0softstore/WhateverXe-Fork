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

// The DisplayPort link config above does not reach HDMI ports (no setLinkConfig
// call was observed for HDMI). WindowServer sets the controller colour depth
// itself: setAttributeForConnection('\0dpd') stores it at fb+0x44EC, the
// transcoder bpc; getAttributeForConnection('\0grc') reports the supported
// depths. Observed with the 4K30 TV: 10 bpc with the PLL at the 297 MHz pixel
// clock (garbled or no picture). For an HDMI connection report and accept
// 8 bits per component only. IOGraphics component-bit codes: 1 six, 2 eight,
// 4 ten, 8 twelve, 0x10 fourteen, 0x20 sixteen bits. getAttributeForConnection
// is already routed by the Display13 backend (wrapAlderLakeNConnectionAttr),
// which also verifies its original entry, so the supported-depth clamp runs in
// that wrapper and only setAttributeForConnection is routed here.
static constexpr Entry setAttribute={"__ZN21AppleIntelFramebuffer25setAttributeForConnectionEijm",0x352d4,
	{0x55,0x48,0x89,0xe5,0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x53,0x48,0x83,0xec,0x18,0x48,0xff,0x05,0x9c,0x5b,0x0a,0x00}};
constexpr uint32_t ControllerDepth=0x00647064,ControllerDepthsSupported=0x00677263; // '\0dpd', '\0grc'
constexpr uint64_t Depth8=2,DeepBits=0xFC; // IOGraphics codes, not link-config flags
// A depth request above 8 bits becomes 8 bits; other bits are kept.
constexpr uint64_t clampDepth(uint64_t v) {return v&DeepBits ? (v&~uint64_t(0xFF))|Depth8 : v;}
// Supported depths without the deep ones; 8 bits stays offered if any deep one was.
constexpr uint64_t clampSupported(uint64_t m) {return m&DeepBits ? (m&~DeepBits)|Depth8 : m;}
// The depth also arrives inside the mode: AppleGraphicsDevicePolicy offers each
// HDMI mode in several IODetailedTimingInformationV2 variants (pixelEncoding,
// bitsPerColorComponent; the native validateDetailedTiming reads them, see the
// description layout below). Observed for the 4K30 TV: RGB 8-bit, RGB 10-bit and YCbCr 4:4:4
// 8/10-bit variants, and macOS chose YCbCr 4:4:4 10-bit with BT.2020
// colorimetry (wrong colours or no picture: the donor clocks TMDS at the pixel
// clock and does not convert to YCbCr). The descriptions validated here carry
// capability masks (observed encoding 5 = RGB|YCbCr 4:2:2), not the final
// variant: rejecting non-RGB masks removed every HDMI mode. Narrow them in place
// instead, on an HDMI connection: encoding to RGB (the HDMI baseline every sink
// accepts) and depth to at most 8 bits (8 bits when only deeper ones were set).
static constexpr Entry validateTiming={"__ZN21AppleIntelFramebuffer22validateDetailedTimingEPvy",0x2ffca,
	{0x55,0x48,0x89,0xe5,0x41,0x57,0x41,0x56,0x41,0x55,0x41,0x54,0x53,0x48,0x81,0xec,0xc8,0x00,0x00,0x00,0x48,0x89,0xd1,0x49}};
// The validated description is not a bare IODetailedTimingInformationV2: the
// native validateDetailedTiming copies desc+0x34.. into its local V2 (desc+0x7C ->
// V2+0x48, desc+0xBC -> pixelEncoding +0x88, desc+0xBE -> bitsPerColorComponent
// +0x8A, desc+0xC0 -> colorimetry +0x8C). An earlier revision used the V2 offsets
// on the description and rewrote vertical blanking (V2+0x54) instead.
constexpr size_t TimingV2=0x34,TimingEncoding=TimingV2+0x88,TimingBits=TimingV2+0x8A,TimingColorimetry=TimingV2+0x8C;
static_assert(TimingEncoding==0xBC && TimingBits==0xBE && TimingColorimetry==0xC0,"description layout");
// The fields arrive empty (observed 0 for every HDMI validation): the native
// validation asks the display policy (controller+0x1BF8) and copies its chosen
// variant back into desc+0x38..0xC1 (0x302BE..0x3046E), encoding, depth and
// colorimetry included, then validates bandwidth/lanes with it. So narrow after
// a successful native validation. Colorimetry follows the RGB 8-bit variant the
// policy itself offered (pColometry 0x80, observed with pEnc 1/pBPC 2) instead
// of the wide 0x100 it pairs with 10-bit/YCbCr; range (+0xC2) is not written back
// natively and stays.
constexpr uint16_t ColorimetryWide=0x100,ColorimetryDefault=0x80;
constexpr uint16_t narrowColorimetry(uint16_t c) {return c==ColorimetryWide ? ColorimetryDefault : c;}
constexpr uint16_t EncodingRGB444=1; // kIOPixelEncodingRGB444; 0 = unspecified
constexpr uint16_t narrowEncoding(uint16_t encoding) {return encoding ? EncodingRGB444 : 0;}
constexpr uint16_t narrowBits(uint16_t bits) {return bits&DeepBits ? uint16_t((bits&~DeepBits)|Depth8) : bits;}
// The mode change itself: setDisplayMode -> setupDisplayTiming(in, out) asks the
// display policy (kAGDCRegisterLinkModesetCallback, controller+0x1BF8) for the
// variant and writes its pixelEncoding/bitsPerColorComponent/colorimetry/
// dynamicRange into the output V2 (out+0x88/+0x8A/+0x8C/+0x8E at 0x684A2 and
// 0x68782). Validation never carried it (observed: 328 HDMI validations, all with
// encoding and depth 0), while the HDMI transcoder came up at 10 bpc. Narrow the
// output timing after setupDisplayTiming returns, on an HDMI connection.
static constexpr Entry setupTiming={"__ZN21AppleIntelFramebuffer18setupDisplayTimingEPK29IODetailedTimingInformationV2PS0_",0x6814c,
	{0x55,0x48,0x89,0xe5,0x41,0x57,0x41,0x56,0x41,0x54,0x53,0x48,0x81,0xec,0xb0,0x00,0x00,0x00,0x49,0x89,0xd6,0x48,0x89,0xf3}};
constexpr size_t ModesetEncoding=0x88,ModesetBits=0x8A,ModesetColorimetry=0x8C; // V2 offsets of the output timing
inline bool attributesMatch(const uint8_t *image,size_t size) {
	return image && size>setAttribute.offset+sizeof(setAttribute.prefix) && size>validateTiming.offset+sizeof(validateTiming.prefix) &&
		!memcmp(image+setAttribute.offset,setAttribute.prefix,sizeof(setAttribute.prefix)) &&
		!memcmp(image+validateTiming.offset,validateTiming.prefix,sizeof(validateTiming.prefix)) &&
		size>setupTiming.offset+sizeof(setupTiming.prefix) && !memcmp(image+setupTiming.offset,setupTiming.prefix,sizeof(setupTiming.prefix));
}
// One variant (validation description or modeset output) narrowed in place.
struct Variant {uint16_t encoding,bits,colorimetry;};
constexpr Variant narrow(Variant v) {
	const Variant n {narrowEncoding(v.encoding),narrowBits(v.bits),v.colorimetry};
	return n.encoding!=v.encoding || n.bits!=v.bits ? Variant {n.encoding,n.bits,narrowColorimetry(v.colorimetry)} : v;
}
}
#endif
