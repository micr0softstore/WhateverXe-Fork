// Contract: DisplaySnapshot (kern_display_snapshot.hpp), the temporary DEBUG
// diagnostic read by tools/display_snapshot.py. The slot layout is what the
// decoder assumes: globals first, then per pipe the banked registers at
// +0x1000*pipe, TRANS_CLK_SEL, scaler 1 control, DE pipe ISR and IIR. capture
// only reads, once per slot, in slot order. Boundaries: the kernel thread call,
// the MMIO map and the hardware values themselves.
#include "kern_display_snapshot.hpp"
#include <cassert>
#include <cstdio>
#include <set>
#include <vector>
using namespace DisplaySnapshot;
int main() {
	static_assert(Count==17+3*18 && sizeof(Record)==4*(4+71));
	assert(registerAt(0)==0x46000 && registerAt(16)==0xC4030);
	for (unsigned p=0;p<Pipes;++p) {
		const unsigned b=17+p*PerPipe;
		assert(registerAt(b)==0x60000+0x1000*p && registerAt(b+5)==0x60400+0x1000*p && registerAt(b+7)==0x70008+0x1000*p);
		assert(registerAt(b+13)==0x70040+0x1000*p && registerAt(b+14)==0x46140+4*p && registerAt(b+15)==0x68180+0x800*p);
		assert(registerAt(b+16)==0x44400+0x10*p && registerAt(b+17)==0x44408+0x10*p);
	}
	std::set<uint32_t> unique;for (unsigned i=0;i<Count;++i) {assert(!(registerAt(i)&3) && registerAt(i)<0x1000000);unique.insert(registerAt(i));}
	assert(unique.size()==Count);
	std::vector<uint32_t> order;Record r {};
	capture([&](uint32_t reg){order.push_back(reg);return reg^0xA5A5A5A5U;},r);
	assert(order.size()==Count);
	for (unsigned i=0;i<Count;++i) assert(order[i]==registerAt(i) && r.values[i]==(registerAt(i)^0xA5A5A5A5U));
	puts("display snapshot: decoder slot layout, distinct aligned registers, one ordered read each");
}
