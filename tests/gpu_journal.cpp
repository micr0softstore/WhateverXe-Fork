// Contract: GPUJournal::Ring (kern_gpu_journal.hpp), the fixed NVRAM layout of the
// GPU hang journal decoded by tools/gpu_journal.py.
//
// Basis: hang evidence must survive a forced power-off; only a bounded, versioned
// record of the newest events fits NVRAM. Tested path: append, wrap-around and
// serialization against the documented byte layout (header magic/version/
// capacity/written/first time, 32-byte events oldest first, unused slots zero).
// Counterexamples: a too-small output buffer writes nothing; the sequence number
// is assigned by the ring, not the caller; the first-event time is kept across a
// wrap. NVRAM access, the thread call and the register reads are boundaries.
#include "kern_gpu_journal.hpp"
#include <cassert>
#include <cstdio>

using namespace GPUJournal;

static Event make(uint32_t seconds,uint8_t type,uint32_t tag) {
	Event e {};e.seconds=seconds;e.type=type;e.engine=static_cast<uint8_t>(tag&7);e.sequence=0xBEEF;
	for (unsigned i=0;i<6;++i) e.v[i]=tag*16+i;
	return e;
}
static Header header(const uint8_t *b) {Header h;memcpy(&h,b,sizeof(h));return h;}
static Event event(const uint8_t *b,unsigned i) {Event e;memcpy(&e,b+sizeof(Header)+i*sizeof(Event),sizeof(e));return e;}

int main() {
	static_assert(Bytes==16+8*32,"documented size");
	uint8_t out[Bytes];
	{
		Ring r;
		assert(r.serialize(out,sizeof(out))==Bytes);
		const auto h=header(out);
		assert(h.magic==Magic && h.version==Version && h.capacity==Capacity && h.written==0 && h.firstSeconds==0);
		for (size_t i=sizeof(Header);i<Bytes;++i) assert(!out[i]);
	}
	{
		Ring r;
		for (uint32_t i=0;i<3;++i) r.append(make(1000+i,Recovery,i));
		assert(r.serialize(out,sizeof(out))==Bytes);
		const auto h=header(out);
		assert(h.written==3 && h.firstSeconds==1000);
		for (unsigned i=0;i<3;++i) {
			const auto e=event(out,i);
			assert(e.seconds==1000+i && e.type==Recovery && e.sequence==i+1 && e.v[5]==i*16+5);
		}
		for (size_t i=sizeof(Header)+3*sizeof(Event);i<Bytes;++i) assert(!out[i]);
		uint8_t small[Bytes-1];memset(small,0xAA,sizeof(small));
		assert(!r.serialize(small,sizeof(small)) && small[0]==0xAA);
		assert(!r.serialize(nullptr,Bytes));
	}
	{
		Ring r;
		const uint32_t total=Capacity*2+3;
		for (uint32_t i=0;i<total;++i) r.append(make(2000+i,i%2 ? ResetBegin : ResetEnd,i));
		assert(r.serialize(out,sizeof(out))==Bytes);
		const auto h=header(out);
		assert(h.written==total && h.firstSeconds==2000);
		for (unsigned i=0;i<Capacity;++i) {
			const auto e=event(out,i);const uint32_t n=total-Capacity+i;
			assert(e.seconds==2000+n && e.sequence==n+1 && e.v[0]==n*16);
		}
	}
	puts("gpu journal: empty, partial and wrapped rings serialize to the documented layout; short buffers untouched");
}
