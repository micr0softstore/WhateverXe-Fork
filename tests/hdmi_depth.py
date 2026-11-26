#!/usr/bin/env python3
"""HDMI colour depth on the donor framebuffer (kern_hdmi_depth.hpp).

Contract. A link configuration handed to AppleIntelPort::setLinkConfig for a
port WhateverXe wires as HDMI (TMDS) asks for 8 bits per component instead of
10: flags bit 1 is replaced by bit 0 in a copy, every other byte unchanged; the
caller's configuration is never written. Non-HDMI ports (eDP/DP, unwired, port
identity mismatch), a null configuration and an 8-bit request pass unchanged.
Basis: the donor's allocateDisplayPathResources takes the colour depth from those
flags, its TMDS clock ignores depth (HDMI deep colour needs 1.25x at 10 bpc), and
an observed 4K30 TV showed garbled colour at 10 bpc with the PLL at pixel clock.

Executes the production installer and wrapper from kern_xe.cpp. Counterexamples:
a changed prefix byte, an offset mismatch, a failed route, the opt-out. With a
donor path the exact entry is checked in the real driver. Boundaries: Lilu
routing, the donor setLinkConfig body and its consumers, the display policy, the
TMDS PLL and the physical sink.
"""
from pathlib import Path
import re, subprocess, sys, tempfile

r = Path(__file__).resolve().parents[1]
s = (r/'WhateverXe/kern_xe.cpp').read_text()
def grab(pattern):
    m = re.search(pattern, s, re.S); assert m, pattern; return m.group()
installer = grab(r'bool XE::processHDMIDepth\(.*?\n\}')
wrapper = grab(r'uint32_t XE::wrapTGLSetLinkConfig\(void \*port,void \*config\) \{.*?\n\}')
assert s.count('processHDMIDepth(patcher,index,address,size)') == 1

code = r'''
#include "kern_hdmi_depth.hpp"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iterator>
#include <vector>
using mach_vm_address_t=uintptr_t;
bool optOut=false;
bool checkKernelArgument(const char *a){return optOut && !strcmp(a,"-wex-hdmi-deepcolor");}
template<class F,class O>F FunctionCast(F,O o){return reinterpret_cast<F>(o);}
struct OSObject {};
struct IORegistryEntry {
 unsigned sets=0;uint32_t last[6] {};
 static IORegistryEntry *getRegistryRoot(){static IORegistryEntry r;return &r;}
 void setProperty(const char *k,const void *v,unsigned n){assert(!strcmp(k,"WEXHDMIDepth") && n==24);memcpy(last,v,24);++sets;}
};
struct KernelPatcher {
 struct RouteRequest {const char *symbol;uintptr_t *original;
  template<class F>RouteRequest(const char*s,F,uintptr_t&o):symbol(s),original(&o){}};
 unsigned routed=0;bool failRoute=false;long shift=0;
 template<class T>T solveSymbol(size_t,const char *s,uintptr_t a,size_t){assert(!strcmp(s,HDMIDepth::entry.symbol));return a+HDMIDepth::entry.offset+shift;}
 void clearError(){}
 bool routeMultipleShort(size_t,RouteRequest *rs,unsigned n,uintptr_t a,size_t z){
  *rs[0].original=solveSymbol<uintptr_t>(0,rs[0].symbol,a,z);if(failRoute)return false;routed+=n;return true;}
};
struct XE {
 mach_vm_address_t orgTGLSetLinkConfig=0;
 uint32_t hdmiMask=0;
 bool framebufferHDMIEligible(const uint32_t *config) const {return config[0]<9 && (hdmiMask&(1U<<config[0]));}
 bool processHDMIDepth(KernelPatcher&,size_t,mach_vm_address_t,size_t);
 static uint32_t wrapTGLSetLinkConfig(void *port,void *config);
 static XE *callbackXE;
};
XE *XE::callbackXE;
INSTALLER
WRAPPER

// Donor model: the original copies the configuration it receives.
uint8_t seen[HDMIDepth::ConfigBytes];unsigned calls;void *seenPort;
uint32_t nativeSetLinkConfig(void *port,void *config){++calls;seenPort=port;if(config)memcpy(seen,config,sizeof(seen));else memset(seen,0,sizeof(seen));return 0;}
struct Port {alignas(8) uint8_t bytes[0x600] {};uint32_t config[6] {};
 Port(uint32_t ddi){config[0]=ddi;auto c=config;memcpy(bytes+0x548,&c,8);memcpy(bytes+0x120,&ddi,4);}};
std::vector<uint8_t> link(uint32_t flags){std::vector<uint8_t> v(HDMIDepth::ConfigBytes);
 for(size_t i=0;i<v.size();++i)v[i]=uint8_t(0x40+i);memcpy(v.data()+HDMIDepth::FlagsOffset,&flags,4);return v;}
uint32_t flagsOf(const uint8_t *c){uint32_t f;memcpy(&f,c+HDMIDepth::FlagsOffset,4);return f;}

int main(int argc,char **argv){
 using namespace HDMIDepth;
 static_assert(clamp(Bits10)==Bits8 && clamp(Bits10|Bits8)==Bits8 && clamp(Bits8)==Bits8 && clamp(0)==0);
 static_assert(clamp(0x12)==0x11 && clamp(0x10)==0x10 && ConfigBytes==0x1c && FlagsOffset==0x18);
 // Installer.
 std::vector<uint8_t> image(MinimumImage+0x40);
 if(argc>1){std::ifstream f(argv[1],std::ios::binary);image.assign(std::istreambuf_iterator<char>(f),{});
  assert(!memcmp(image.data()+entry.offset,entry.prefix,sizeof(entry.prefix)));}
 else memcpy(image.data()+entry.offset,entry.prefix,sizeof(entry.prefix));
 auto install=[&](std::vector<uint8_t> b,KernelPatcher &p){XE x;const bool ok=x.processHDMIDepth(p,0,(uintptr_t)b.data(),b.size());
  assert(ok ? x.orgTGLSetLinkConfig==(uintptr_t)b.data()+entry.offset : !x.orgTGLSetLinkConfig);return ok;};
 {KernelPatcher p;assert(install(image,p) && p.routed==1);}
 for(size_t i=0;i<sizeof(entry.prefix);++i){auto b=image;b[entry.offset+i]^=1;KernelPatcher p;assert(!install(b,p)&&!p.routed);}
 {KernelPatcher p;p.shift=1;assert(!install(image,p)&&!p.routed);}
 {KernelPatcher p;p.failRoute=true;assert(!install(image,p));}
 {KernelPatcher p;optOut=true;assert(!install(image,p)&&!p.routed);optOut=false;}
 // Wrapper.
 XE x;XE::callbackXE=&x;x.orgTGLSetLinkConfig=reinterpret_cast<uintptr_t>(nativeSetLinkConfig);x.hdmiMask=1U<<1;
 auto run=[&](Port &port,uint32_t flags,uint32_t expected){auto c=link(flags);const auto original=c;calls=0;
  assert(XE::wrapTGLSetLinkConfig(port.bytes,c.data())==0 && calls==1 && seenPort==port.bytes);
  assert(c==original); // the caller's configuration is never written
  assert(flagsOf(seen)==expected);
  for(size_t i=0;i<ConfigBytes;++i)if(i<FlagsOffset||i>=FlagsOffset+4)assert(seen[i]==original[i]);};
 Port hdmi(1),edp(0),other(2);
 run(hdmi,Bits10,Bits8);run(hdmi,Bits10|Bits8,Bits8);run(hdmi,Bits8,Bits8);run(hdmi,0x12,0x11);
 auto *root=IORegistryEntry::getRegistryRoot();
 assert(root->last[2]==1 && root->last[3]==1 && root->last[4]==0x12 && root->last[5]==0x11 && root->last[1]==3);
 run(edp,Bits10,Bits10);run(other,Bits10,Bits10);
 assert(root->last[2]==2 && root->last[3]==0 && root->last[4]==Bits10 && root->last[5]==Bits10 && root->last[1]==3);
 {Port bad(1);uint32_t wrong=5;memcpy(bad.bytes+0x120,&wrong,4);run(bad,Bits10,Bits10);}
 {Port none(1);memset(none.bytes+0x548,0,8);run(none,Bits10,Bits10);}
 {calls=0;const auto sets=root->sets;assert(XE::wrapTGLSetLinkConfig(hdmi.bytes,nullptr)==0 && calls==1 && root->sets==sets);} // native clears; nothing recorded
 puts(argc>1 ? "PASS HDMI depth: real donor entry, installer, TMDS 10-bit requests become 8-bit in a copy"
             : "PASS HDMI depth: installer, TMDS 10-bit requests become 8-bit in a copy, other ports unchanged");
}
'''
code = code.replace('INSTALLER', installer).replace('WRAPPER', wrapper)
with tempfile.TemporaryDirectory(prefix='wex-hdmi-depth-') as d:
    p = Path(d)
    (p/'test.cpp').write_text(code)
    subprocess.run(['clang++','-std=c++17','-O1','-fsanitize=address,undefined','-I'+str(r/'WhateverXe'),
                    str(p/'test.cpp'),'-o',str(p/'test')], check=True)
    subprocess.run([str(p/'test')]+sys.argv[1:], check=True)
