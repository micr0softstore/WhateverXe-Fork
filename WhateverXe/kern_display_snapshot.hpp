#ifndef kern_display_snapshot_hpp
#define kern_display_snapshot_hpp
#include <stddef.h>
#include <stdint.h>

// Temporary diagnostic (DEBUG builds): read-only display register snapshots
// around external hot-plugs, to explain an external display without signal.
// Decoded by tools/display_snapshot.py. Not a contract; remove once explained.
namespace DisplaySnapshot {
constexpr uint32_t Magic=0x50534457; // "WDSP"
constexpr uint32_t Version=1;
// Global registers (Display13 / Gen12): CDCLK, Combo PLLs and clock mux, DDI
// buffers A/B, power wells, DBUF, port and south hot-plug status.
constexpr uint32_t Global[]={
	0x46000,0x46070,0x46010,0x46014,0x164284,0x164288,0x16428C,0x164290,0x164280,
	0x64000,0x64100,0x45404,0x45454,0x45008,0x44440,0xC4000,0xC4030};
// Per pipe/transcoder A..C at +0x1000*pipe: H/V total and sync, source size,
// DDI function control 1/2, TRANS_CONF, plane 1 control/size/surface/live/DDB,
// frame counter. Then TRANS_CLK_SEL, scaler 1 control and DE pipe ISR/IIR,
// which use their own strides.
constexpr uint32_t Banked[]={
	0x60000,0x60008,0x6000C,0x60014,0x6001C,0x60400,0x60404,0x70008,
	0x70180,0x70190,0x7019C,0x701AC,0x7027C,0x70040};
constexpr unsigned Pipes=3,PerPipe=sizeof(Banked)/4+4;
constexpr unsigned Count=sizeof(Global)/4+Pipes*PerPipe;
constexpr unsigned Header=4; // magic|version<<24... see Record
struct Record {
	uint32_t magic;     // Magic
	uint32_t seconds;   // uptime seconds
	uint32_t trigger;   // ddi | hpdLow<<8 | step<<16 (step 0xFF: periodic)
	uint32_t sequence;
	uint32_t values[Count];
};
static_assert(sizeof(Record)==(Header+Count)*4,"snapshot layout");

constexpr uint32_t pipeRegister(unsigned pipe,unsigned index) {
	return index<sizeof(Banked)/4 ? Banked[index]+0x1000*pipe :
		index==sizeof(Banked)/4 ? 0x46140+4*pipe :
		index==sizeof(Banked)/4+1 ? 0x68180+0x800*pipe :
		index==sizeof(Banked)/4+2 ? 0x44400+0x10*pipe : 0x44408+0x10*pipe;
}
// The register of snapshot slot i.
constexpr uint32_t registerAt(unsigned i) {
	return i<sizeof(Global)/4 ? Global[i] :
		pipeRegister((i-sizeof(Global)/4)/PerPipe,(i-sizeof(Global)/4)%PerPipe);
}
// Fill values with read(register) in slot order; read must only read.
template<class Read> void capture(Read read,Record &r) {
	for (unsigned i=0;i<Count;++i) r.values[i]=read(registerAt(i));
}
}
#endif
