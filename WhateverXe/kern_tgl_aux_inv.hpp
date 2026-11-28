// Gen12 AUX table invalidation completion wait (trial, non-Tiger-Lake only).
//
// The donor's IGHardwareRingBuffer::writeFlushAuxTLB writes only
// MI_LOAD_REGISTER_IMM(engine AUX_INV register, 1) and does not wait for the
// invalidation. Linux gen12_emit_aux_table_inv (v6.12) follows the same LRI
// with an MI_SEMAPHORE_WAIT polling that register until it reads 0, inside a
// pre-parser-disabled section, so later commands cannot use stale AUX-TT
// (compression metadata) translations.
#ifndef kern_tgl_aux_inv_hpp
#define kern_tgl_aux_inv_hpp
#include <stddef.h>
#include <stdint.h>
#include <string.h>
namespace TGLAuxInv {
// waitForSpace reserves the native 3 DWORDs with `add r13d,3`; the trial
// reserves 2 (pre-parser off/on) + 5 (semaphore wait) more.
constexpr uint32_t ReserveSite=0x417AD, WriteEntry=0x42A22, RegisterTable=0xBE940;
static constexpr uint8_t reserveNative[]={0x41,0x83,0xC5,0x03,0x41,0xC6,0x46,0x6E,0x01};
static constexpr uint8_t reserveTrial[] ={0x41,0x83,0xC5,0x0A};
static constexpr uint8_t writeHead[]={0x55,0x48,0x89,0xE5,0x48,0x83,0xEC,0x10,0x48,0x0F,0xBE,0x47,0x40,0x48,0x83,0xF8,0x05,
	0x77,0x2D,0xB9,0x2B,0,0,0,0x0F,0xA3,0xC1};
constexpr uint32_t EngineMask=0x2B, ExtraDwords=7;
// Native per-engine LRI header + register (index = ring+0x40).
static constexpr uint64_t registerTable[6]={0x420811000001,0x42C811000001,0x420811000001,0x421811000001,0x420811000001,0x423811000001};
constexpr uint32_t PreparserDisable=0x02800101, PreparserEnable=0x02800100;
// MI_SEMAPHORE_WAIT_TOKEN | REGISTER_POLL | POLL | SAD_EQ_SDD, then SDD 0, register, 0, 0.
constexpr uint32_t SemaphoreWait=(0x1Cu<<23)|3u|(1u<<16)|(1u<<15)|(4u<<12);
inline bool engineHandled(int8_t engine) {return engine>=0 && engine<=5 && ((EngineMask>>engine)&1);}
inline uint32_t registerFor(int8_t engine) {return static_cast<uint32_t>(registerTable[engine]>>32);}
inline void waitWords(uint32_t reg,uint32_t out[5]) {out[0]=SemaphoreWait;out[1]=0;out[2]=reg;out[3]=0;out[4]=0;}
inline bool matches(const uint8_t *image,size_t size) {
	return image && size>RegisterTable+sizeof(registerTable) &&
		!memcmp(image+ReserveSite,reserveNative,sizeof(reserveNative)) &&
		!memcmp(image+WriteEntry,writeHead,sizeof(writeHead)) &&
		!memcmp(image+RegisterTable,registerTable,sizeof(registerTable));
}
}
#endif
