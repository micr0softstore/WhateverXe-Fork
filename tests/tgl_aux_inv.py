#!/usr/bin/env python3
"""AUX-TT invalidation completion wait (kern_tgl_aux_inv.hpp, trial).

Contract. The donor's IGHardwareRingBuffer::writeFlushAuxTLB emits only
MI_LOAD_REGISTER_IMM(engine AUX_INV register, 1); waitForSpace reserves its 3
DWORDs (`add r13d,3` at 0x417AD). Linux v6.12 gen12_emit_aux_table_inv follows
the LRI with MI_SEMAPHORE_WAIT polling the same register until it reads 0, in a
pre-parser-disabled section. On non-Tiger-Lake GPUs the trial reserves 7 more
DWORDs and wraps the writer: pre-parser off, native LRI, register poll, pre-parser
on. Engines outside the native table mask (0x2B) keep the native writer unchanged.

Independent expectations come from Linux: MI_SEMAPHORE_WAIT_TOKEN =
MI_INSTR(0x1c, 3), REGISTER_POLL bit 16, POLL bit 15, SAD_EQ_SDD (4 << 12); the
AUX_INV registers 0x4208 (RCS), 0x42C8 (CCS0), 0x4218 (VD0), 0x4238 (VE0); the
pre-parser control MI_ARB_CHECK | 1 << 8 | state.

Executes the production wrapper and installer from kern_xe.cpp against stubs.
Counterexamples: each guarded byte, a changed symbol address, a failed route
(reservation restored), not requested, and unhandled engines. With an
accelerator path the reservation site, writer entry and register table are
checked in the real driver. Boundaries: Lilu patching, ring space accounting
beyond the reservation, GPU execution and whether the wait changes rendering.
"""
from pathlib import Path
import re, subprocess, sys, tempfile

r = Path(__file__).resolve().parents[1]
s = (r/'WhateverXe/kern_xe.cpp').read_text()
def grab(pattern):
    m = re.search(pattern, s, re.S); assert m, pattern; return m.group()
wrapper = grab(r'uintptr_t tglOrigAuxTLBWrite \{\};.*?\nbool tglAuxWaitSerialize\(.*?\n\}')
installer = grab(r'static bool tglAuxWaitRequested \{\};\nstatic __attribute__\(\(noinline\)\) void tglInstallAuxWait\(.*?\n\}')
assert s.count('tglInstallAuxWait(patcher,currentGraphics,index,address,size);') == 1
assert 'tglAuxWaitRequested=semaphoreTLBOK && xeProfile.family!=XELP::Family::TigerLake;' in s

code = r'''
#include "kern_tgl_aux_inv.hpp"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iterator>
#include <vector>
using mach_vm_address_t=uintptr_t;
template<class F,class O>F FunctionCast(F,O o){return reinterpret_cast<F>(o);}
template<class T,size_t N>constexpr size_t arrsize(T(&)[N]){return N;}
struct OSSerialize;struct OSData{static OSData *withBytes(const void*,size_t){return nullptr;}bool serialize(OSSerialize*){return false;}void release(){}};
struct OSObject{void release(){}};
struct OSSerializer:OSObject{static OSSerializer *forTarget(void*,bool(*)(void*,void*,OSSerialize*)){return nullptr;}};
struct IORegistryEntry{int ready=-1;static IORegistryEntry *getRegistryRoot(){static IORegistryEntry r;return &r;}
 void setProperty(const char *k,bool v){assert(!strcmp(k,"TGLAuxInvalidateWaitReady"));ready=v;}
 void setProperty(const char*,OSObject*){}};
struct KernelPatcher {
 enum class Error{NoError,Fail};struct KextInfo{};
 struct LookupPatch{KextInfo *kext;const uint8_t *find,*replace;size_t size,count;};
 struct RouteRequest{const char *symbol;void *to;uintptr_t *org;template<class F>RouteRequest(const char*s,F f,uintptr_t &o):symbol(s),to((void*)f),org(&o){}};
 Error err=Error::NoError;bool failRoute=false;long shift=0;unsigned routes=0,patches=0;
 Error getError(){return err;}void clearError(){err=Error::NoError;}
 template<class T>T solveSymbol(size_t,const char *n,uintptr_t a,size_t){assert(!strcmp(n,"__ZN20IGHardwareRingBuffer16writeFlushAuxTLBEv"));return a+TGLAuxInv::WriteEntry+shift;}
 void applyLookupPatch(LookupPatch *p,uint8_t *site,size_t){++patches;if(memcmp(site,p->find,p->size)){err=Error::Fail;return;}memcpy(site,p->replace,p->size);}
 bool routeMultiple(size_t,RouteRequest *r,size_t n,uintptr_t a,size_t){if(failRoute)return false;*r[0].org=a+TGLAuxInv::WriteEntry;routes+=n;return true;}
};
uintptr_t tglRCSWriteBuffer;
WRAPPER
INSTALLER
// Ring model: native writer emits the donor LRI for the ring's engine.
std::vector<uint32_t> stream;
static bool ringWrite(void*,const uint32_t *w,uint32_t n){stream.insert(stream.end(),w,w+n);return true;}
static void nativeAux(void *ring){auto e=*((int8_t*)ring+0x40);
 if(e<0||e>5||!((0x2B>>e)&1))return; // donor: no LRI outside its table mask
 uint64_t q=TGLAuxInv::registerTable[e];uint32_t w[3]={uint32_t(q),uint32_t(q>>32),1};stream.insert(stream.end(),w,w+3);}
int main(int argc,char **argv){
 using namespace TGLAuxInv;
 // Independent Linux encodings.
 const uint32_t MI_SEMAPHORE_WAIT_TOKEN=(0x1cu<<23)|3,REG_POLL=1u<<16,POLL=1u<<15,SAD_EQ_SDD=4u<<12;
 assert(SemaphoreWait==(MI_SEMAPHORE_WAIT_TOKEN|REG_POLL|POLL|SAD_EQ_SDD) && SemaphoreWait==0x0E01C003);
 const uint32_t MI_ARB_CHECK=0x05u<<23;assert(PreparserDisable==(MI_ARB_CHECK|1u<<8|1) && PreparserEnable==(MI_ARB_CHECK|1u<<8));
 const uint32_t linuxReg[6]={0x4208,0x42C8,0,0x4218,0,0x4238}; // RCS0, CCS0, -, VD0, -, VE0 (donor table order)
 for(int e=0;e<6;++e) if(engineHandled(e)) {assert(uint32_t(registerTable[e])==0x11000001 && registerFor(e)==linuxReg[e]);}
 assert(!engineHandled(2)&&!engineHandled(4)&&!engineHandled(-1)&&!engineHandled(6));
 // Reservation: native 3 + the wrapper's extra DWORDs.
 assert(reserveTrial[3]==3+ExtraDwords && !memcmp(reserveTrial,reserveNative,3));
 // Wrapper.
 tglRCSWriteBuffer=(uintptr_t)ringWrite;tglOrigAuxTLBWrite=(uintptr_t)nativeAux;
 for(int e=-1;e<=6;++e){uint8_t ring[0x80]{};ring[0x40]=uint8_t(e);stream.clear();tglAuxTLBWrite(ring);
  if(!engineHandled(e)){assert(stream.empty());continue;}
  const std::vector<uint32_t> want={PreparserDisable,0x11000001,linuxReg[e],1,SemaphoreWait,0,linuxReg[e],0,0,PreparserEnable};
  assert(stream==want && stream.size()==3+ExtraDwords);}
 assert(tglAuxWaitCounters[0]==4 && tglAuxWaitCounters[1]==4);
 // Installer.
 std::vector<uint8_t> image(RegisterTable+sizeof(registerTable)+64);
 if(argc>1){std::ifstream f(argv[1],std::ios::binary);image.assign(std::istreambuf_iterator<char>(f),{});assert(matches(image.data(),image.size()));}
 else{memcpy(&image[ReserveSite],reserveNative,sizeof(reserveNative));memcpy(&image[WriteEntry],writeHead,sizeof(writeHead));memcpy(&image[RegisterTable],registerTable,sizeof(registerTable));}
 KernelPatcher::KextInfo kext;auto *root=IORegistryEntry::getRegistryRoot();
 auto install=[&](std::vector<uint8_t> b,KernelPatcher &p,bool requested){tglAuxWaitRequested=requested;tglOrigAuxTLBWrite=0;root->ready=-1;
  tglInstallAuxWait(p,&kext,0,(uintptr_t)b.data(),b.size());assert(root->ready!=-1);return std::make_pair(root->ready==1,b);};
 {KernelPatcher p;auto [ok,b]=install(image,p,true);assert(ok && p.routes==1 && !memcmp(&b[ReserveSite],reserveTrial,4) && !memcmp(&b[ReserveSite+4],reserveNative+4,5));}
 {KernelPatcher p;auto [ok,b]=install(image,p,false);assert(!ok && !p.patches && !p.routes && b==image);}
 {KernelPatcher p;p.shift=1;auto [ok,b]=install(image,p,true);assert(!ok && !p.patches && b==image);}
 {KernelPatcher p;p.failRoute=true;auto [ok,b]=install(image,p,true);assert(!ok && p.patches==2 && b==image);} // reservation restored
 {auto saved=tglRCSWriteBuffer;tglRCSWriteBuffer=0;KernelPatcher p;auto [ok,b]=install(image,p,true);assert(!ok && b==image);tglRCSWriteBuffer=saved;}
 size_t guarded[]={ReserveSite,ReserveSite+3,ReserveSite+8,WriteEntry,WriteEntry+sizeof(writeHead)-1,RegisterTable,RegisterTable+4,RegisterTable+sizeof(registerTable)-1};
 for(auto at:guarded){auto b=image;b[at]^=1;KernelPatcher p;auto [ok,out]=install(b,p,true);assert(!ok && !p.patches && out==b);}
 {KernelPatcher p;auto [ok,b]=install(std::vector<uint8_t>(image.begin(),image.begin()+RegisterTable+sizeof(registerTable)),p,true);assert(!ok);}
 puts(argc>1 ? "PASS aux wait: real donor reservation, writer and register table; wrapper stream; installer counterexamples"
             : "PASS aux wait: Linux packet encodings, wrapper stream per engine, reservation accounting, installer counterexamples");
}
'''
code = code.replace('WRAPPER', wrapper).replace('INSTALLER', installer)
with tempfile.TemporaryDirectory(prefix='wex-aux-inv-') as d:
    p = Path(d)
    (p/'test.cpp').write_text(code)
    subprocess.run(['clang++','-std=c++17','-O1','-fsanitize=address,undefined','-I'+str(r/'WhateverXe'),
                    str(p/'test.cpp'),'-o',str(p/'test')], check=True)
    subprocess.run([str(p/'test')]+sys.argv[1:], check=True)
print('CPU contract validation; GPU execution and pixel effects are not established by this test.')
