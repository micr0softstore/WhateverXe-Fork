#ifndef kern_gpu_journal_hpp
#define kern_gpu_journal_hpp
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// GPU hang journal: the last few hang events of a boot, kept in memory and copied
// to NVRAM so that a hang ending in a forced power-off can still be read on the
// next boot (log lines from OpenCore-injected kexts do not reach the persistent
// unified log). Fixed little-endian layout, decoded by tools/gpu_journal.py.
//
// Header (16 bytes): magic "WXGJ", version, ring capacity, events written this
// boot, calendar seconds of the first event. Events (32 bytes): calendar seconds,
// type, engine, sequence, six type-specific words. The ring keeps the newest
// Capacity events; serialize() emits them oldest first.
namespace GPUJournal {
constexpr uint32_t Magic=0x4A475857; // "WXGJ"
constexpr uint8_t Version=1;
constexpr unsigned Capacity=8;
enum Type : uint8_t {
	Features=1,   // v0 flags (1 recovery, 2 release, 4 errorReport, 8 domainReinit), v1/v2 hang-wake calls/balanced
	ResetBegin=2, // v0 base|sibling<<31, v1 killed stamp, v2 wiped mask, v3 IPEHR, v4 ACTHD, v5 EXECLIST_STATUS lo
	ResetEnd=3,   // v0 HEAD, v1 TAIL, v2 EXECLIST_STATUS lo, v3 RING_MODE, v4 HWS_PGA, v5 forced<<31|target low 31 bits
	Recovery=4    // v0 resetOK|blitStamp<<1|forced<<3|index<<8, v1 failures before<<16|after, v2 duration us,
	              // v3 release busy|semaphore<<8|stalled<<16|resets<<24, v4 RC_STATE, v5 MHz|gtWakeCount<<16
	,AccelStall=5 // accelerator startup stage still running after the stall timeout:
	              // v0 stage, v1 seconds since boot, v2/v3 detail low/high
};
struct Event {
	uint32_t seconds;
	uint8_t type, engine;
	uint16_t sequence;
	uint32_t v[6];
};
static_assert(sizeof(Event)==32,"journal event layout");
struct Header {
	uint32_t magic;
	uint8_t version, capacity;
	uint16_t written;
	uint32_t firstSeconds, reserved;
};
static_assert(sizeof(Header)==16,"journal header layout");
constexpr size_t Bytes=sizeof(Header)+Capacity*sizeof(Event);

struct Ring {
	Event events[Capacity] {};
	uint16_t written {};
	uint32_t firstSeconds {};
	void append(const Event &e) {
		if (!written) firstSeconds=e.seconds;
		Event copy=e;copy.sequence=static_cast<uint16_t>(written+1);
		events[written%Capacity]=copy;
		if (written<UINT16_MAX) ++written;
	}
	// Oldest kept event first. Returns the bytes written (Bytes), or 0 if out is too small.
	size_t serialize(uint8_t *out,size_t size) const {
		if (!out || size<Bytes) return 0;
		memset(out,0,Bytes);
		const unsigned kept=written<Capacity ? written : Capacity;
		const Header h {Magic,Version,static_cast<uint8_t>(Capacity),written,firstSeconds,0};
		memcpy(out,&h,sizeof(h));
		const unsigned start=written<Capacity ? 0 : written%Capacity;
		for (unsigned i=0;i<kept;++i)
			memcpy(out+sizeof(Header)+i*sizeof(Event),&events[(start+i)%Capacity],sizeof(Event));
		return Bytes;
	}
};
}
#endif
