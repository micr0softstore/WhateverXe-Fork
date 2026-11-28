#!/usr/bin/env python3
"""Flip on a framebuffer without a display path (kern_flip_guard.hpp).

Contract. AppleIntelFramebuffer::logFBState, called first by PerformFlipTransaction,
dereferences the path selected by fb+0x3FD8 (-1: fb+0x49F0, else fb+0x4A08) at
+0x3640 without a null check; the native online check that follows rejects flips
on a disconnected framebuffer. The wrapper skips logFBState only when that selected
slot is empty and otherwise calls it with the same arguments. Basis: a panic with
HDMI connected at boot, page fault at CR2 0x3640 in logFBState+0x17E from
PerformFlipTransaction during the panel replug window.

Executes the production installer and wrapper from kern_xe.cpp. Counterexamples:
a changed entry or slot-code byte, an offset mismatch, a failed route; each slot
selection with an empty and a present path. With a donor path the exact entry and
the native slot-selection code are checked in the real driver. Boundaries: Lilu
routing, the donor's flip path, WindowServer timing and the hardware.
"""
from pathlib import Path
import re, subprocess, sys, tempfile

r = Path(__file__).resolve().parents[1]
s = (r/'WhateverXe/kern_xe.cpp').read_text()
def grab(pattern):
    m = re.search(pattern, s, re.S); assert m, pattern; return m.group()
installer = grab(r'bool XE::processFlipGuard\(.*?\n\}')
wrapper = grab(r'void XE::wrapFlipLogState\(void \*fb,void \*transaction,void \*args\) \{.*?\n\}')
assert s.count('processFlipGuard(patcher,index,address,size)') == 1

code = r'''
#include "kern_flip_guard.hpp"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iterator>
#include <vector>
using mach_vm_address_t=uintptr_t;
template<class F,class O>F FunctionCast(F,O o){return reinterpret_cast<F>(o);}
struct IORegistryEntry {
 uint32_t last[2] {};unsigned sets=0;
 static IORegistryEntry *getRegistryRoot(){static IORegistryEntry r;return &r;}
 void setProperty(const char *k,const void *v,unsigned n){assert(!strcmp(k,"WEXFlipGuard") && n==8);memcpy(last,v,8);++sets;}
};
struct KernelPatcher {
 struct RouteRequest {const char *symbol;uintptr_t *original;
  template<class F>RouteRequest(const char*s,F,uintptr_t&o):symbol(s),original(&o){}};
 unsigned routed=0;bool failRoute=false;long shift=0;
 template<class T>T solveSymbol(size_t,const char *s,uintptr_t a,size_t){assert(!strcmp(s,FlipGuard::entry.symbol));return a+FlipGuard::entry.offset+shift;}
 void clearError(){}
 bool routeMultipleShort(size_t,RouteRequest *rs,unsigned n,uintptr_t a,size_t z){
  *rs[0].original=solveSymbol<uintptr_t>(0,rs[0].symbol,a,z);if(failRoute)return false;routed+=n;return true;}
};
struct XE {
 mach_vm_address_t orgFlipLogState=0;
 bool processFlipGuard(KernelPatcher&,size_t,mach_vm_address_t,size_t);
 static void wrapFlipLogState(void *fb,void *transaction,void *args);
 static XE *callbackXE;
};
XE *XE::callbackXE;
INSTALLER
WRAPPER
// Donor model: logFBState dereferences the selected path's pipe (+0x3640).
unsigned nativeCalls;void *seenTransaction,*seenArgs;uint32_t seenPipe;
void nativeLog(void *fb,void *t,void *a){
 ++nativeCalls;seenTransaction=t;seenArgs=a;
 if(!fb)return; // a null framebuffer is passed through untouched (model: no dereference)
 auto p=static_cast<const uint8_t *>(FlipGuard::selectedPath(fb));assert(p);memcpy(&seenPipe,p+0x3640,4);
}
struct FB {alignas(8) uint8_t b[0x4B90] {};
 void index(int32_t i){memcpy(b+0x3FD8,&i,4);}
 void slot(size_t at,void *p){memcpy(b+at,&p,8);}};

int main(int argc,char **argv){
 using namespace FlipGuard;
 // Installer.
 std::vector<uint8_t> image(MinimumImage+0x100);
 if(argc>1){std::ifstream f(argv[1],std::ios::binary);image.assign(std::istreambuf_iterator<char>(f),{});
  assert(!memcmp(image.data()+entry.offset,entry.prefix,sizeof(entry.prefix)) && !memcmp(image.data()+SlotCode,slotCode,sizeof(slotCode)));
  // The slot code selects +0x4A08 / +0x49F0 by +0x3FD8 and reads +0x3640.
  assert(image[SlotCode+2]==0xd8 && image[SlotCode+3]==0x3f && image[SlotCode+28]==0x08 && image[SlotCode+29]==0x4a &&
         image[SlotCode+44]==0xf0 && image[SlotCode+45]==0x49 && image[SlotCode+53]==0x40 && image[SlotCode+54]==0x36);}
 else {memcpy(image.data()+entry.offset,entry.prefix,sizeof(entry.prefix));memcpy(image.data()+SlotCode,slotCode,sizeof(slotCode));}
 auto install=[&](std::vector<uint8_t> b,KernelPatcher &p){XE x;const bool ok=x.processFlipGuard(p,0,(uintptr_t)b.data(),b.size());
  assert(ok ? x.orgFlipLogState==(uintptr_t)b.data()+entry.offset : !x.orgFlipLogState);return ok;};
 {KernelPatcher p;assert(install(image,p) && p.routed==1);}
 for(size_t i=0;i<sizeof(entry.prefix);++i){auto b=image;b[entry.offset+i]^=1;KernelPatcher p;assert(!install(b,p)&&!p.routed);}
 for(size_t i=0;i<sizeof(slotCode);++i){auto b=image;b[SlotCode+i]^=1;KernelPatcher p;assert(!install(b,p)&&!p.routed);}
 {KernelPatcher p;p.shift=1;assert(!install(image,p)&&!p.routed);}
 {KernelPatcher p;p.failRoute=true;assert(!install(image,p));}
 {KernelPatcher p;assert(!install(std::vector<uint8_t>(image.begin(),image.begin()+MinimumImage-1),p));}
 // Wrapper.
 XE x;XE::callbackXE=&x;x.orgFlipLogState=reinterpret_cast<uintptr_t>(nativeLog);
 auto *root=IORegistryEntry::getRegistryRoot();
 alignas(8) uint8_t path[0x3700] {};const uint32_t pipe=1;memcpy(path+0x3640,&pipe,4);
 int t,a;
 auto flip=[&](FB &fb){nativeCalls=0;seenPipe=~0U;XE::wrapFlipLogState(fb.b,&t,&a);return nativeCalls;};
 {FB fb;fb.index(-1);fb.slot(SinglePath,path);
  assert(flip(fb)==1 && seenPipe==1 && seenTransaction==&t && seenArgs==&a);}        // single path present
 {FB fb;fb.index(-1);fb.slot(JoinedPath,path);assert(flip(fb)==0 && root->last[1]==1);} // selected (single) slot empty
 {FB fb;fb.index(0);fb.slot(JoinedPath,path);assert(flip(fb)==1 && seenPipe==1);}      // joined list present
 {FB fb;fb.index(0);fb.slot(SinglePath,path);assert(flip(fb)==0 && root->last[1]==2);}  // selected (joined) slot empty
 {FB fb;fb.index(-1);assert(flip(fb)==0 && root->last[1]==3 && root->last[0]==5);}
 {nativeCalls=0;const auto sets=root->sets;XE::wrapFlipLogState(nullptr,&t,&a);assert(nativeCalls==1 && root->sets==sets);}
 puts(argc>1 ? "PASS flip guard: real donor entry and slot code, installer, empty selected path slot skipped"
             : "PASS flip guard: installer, empty selected path slot skipped, present paths reach the native call unchanged");
}
'''
code = code.replace('INSTALLER', installer).replace('WRAPPER', wrapper)
with tempfile.TemporaryDirectory(prefix='wex-flip-guard-') as d:
    p = Path(d)
    (p/'test.cpp').write_text(code)
    subprocess.run(['clang++','-std=c++17','-O1','-fsanitize=address,undefined','-I'+str(r/'WhateverXe'),
                    str(p/'test.cpp'),'-o',str(p/'test')], check=True)
    subprocess.run([str(p/'test')]+sys.argv[1:], check=True)
