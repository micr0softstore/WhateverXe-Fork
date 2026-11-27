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

HDMI ports get no setLinkConfig; WindowServer sets the depth through the
connection attributes. With the Display13 backend the installer also routes
set/getAttributeForConnection: on an HDMI connection a '\0dpd' depth above 8 bits
reaches the donor as 8 bits (other bits kept) and '\0grc' reports no deep
depths (8 bits stays offered). Other attributes, non-HDMI connections and failed
queries pass unchanged. The attribute routes are never installed with the TGL
backend (it routes getAttributeForConnection itself), on a prefix mismatch or a
failed route, which leaves the link-config route in place.

Executes the production installer and wrappers from kern_xe.cpp. Counterexamples:
a changed prefix byte, an offset mismatch, a failed route, the opt-out. With a
donor path the exact entries are checked in the real driver. Boundaries: Lilu
routing, the donor bodies and their consumers, the display policy, WindowServer,
the TMDS PLL and the physical sink.
"""
from pathlib import Path
import re, subprocess, sys, tempfile

r = Path(__file__).resolve().parents[1]
s = (r/'WhateverXe/kern_xe.cpp').read_text()
def grab(pattern):
    m = re.search(pattern, s, re.S); assert m, pattern; return m.group()
installer = grab(r'bool XE::processHDMIDepth\(.*?\n\}')
wrapper = grab(r'uint32_t XE::wrapTGLSetLinkConfig\(void \*port,void \*config\) \{.*?\n\}')
attrs = grab(r'static uint32_t hdmiDepthAttr\[6\] \{\};.*?int XE::wrapHDMIGetAttr\(.*?\n\}')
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
#define arrsize(x) (sizeof(x)/sizeof((x)[0]))
struct OSObject {};struct IOService {};
struct IORegistryEntry {
 unsigned sets=0,attrSets=0;uint32_t last[6] {},attr[6] {};int ready=-1;
 static IORegistryEntry *getRegistryRoot(){static IORegistryEntry r;return &r;}
 void setProperty(const char *k,const void *v,unsigned n){
  assert(n==24);
  if(!strcmp(k,"WEXHDMIDepth")){memcpy(last,v,24);++sets;}
  else {assert(!strcmp(k,"WEXHDMIDepthAttr"));memcpy(attr,v,24);++attrSets;}
 }
 void setProperty(const char *k,bool v){assert(!strcmp(k,"WEXHDMIDepthAttrReady"));ready=v;}
};
struct KernelPatcher {
 struct RouteRequest {const char *symbol;uintptr_t *original;
  template<class F>RouteRequest(const char*s,F,uintptr_t&o):symbol(s),original(&o){}};
 unsigned routed=0,calls=0,failCall=0;long shift=0,attrShift=0;
 template<class T>T solveSymbol(size_t,const char *s,uintptr_t a,size_t){
  for(const auto *e:{&HDMIDepth::entry,&HDMIDepth::setAttribute,&HDMIDepth::getAttribute})
   if(!strcmp(s,e->symbol))return a+e->offset+(e==&HDMIDepth::entry?shift:attrShift);
  assert(false);return 0;}
 void clearError(){}
 bool routeMultipleShort(size_t,RouteRequest *rs,unsigned n,uintptr_t a,size_t z){
  ++calls;for(unsigned i=0;i<n;++i)*rs[i].original=solveSymbol<uintptr_t>(0,rs[i].symbol,a,z);
  if(calls==failCall)return false;routed+=n;return true;}
};
struct XE {
 mach_vm_address_t orgTGLSetLinkConfig=0,orgHDMISetAttr=0,orgHDMIGetAttr=0;
 bool display13FramebufferRequested=true;void *hdmiFB=nullptr;
 bool hdmiConnection(void *fb) const {return fb && fb==hdmiFB;}
 static int wrapHDMISetAttr(IOService *fb,int connect,uint32_t attribute,uintptr_t value);
 static int wrapHDMIGetAttr(IOService *fb,int connect,uint32_t attribute,uintptr_t *value);
 uint32_t hdmiMask=0;
 bool framebufferHDMIEligible(const uint32_t *config) const {return config[0]<9 && (hdmiMask&(1U<<config[0]));}
 bool processHDMIDepth(KernelPatcher&,size_t,mach_vm_address_t,size_t);
 static uint32_t wrapTGLSetLinkConfig(void *port,void *config);
 static XE *callbackXE;
};
XE *XE::callbackXE;
INSTALLER
WRAPPER
ATTRS
// Donor attribute model.
uintptr_t setSeen;uint32_t setAttr;int getResult;uintptr_t nativeSupported;
int nativeSet(IOService*,int,uint32_t a,uintptr_t v){setAttr=a;setSeen=v;return 0;}
int nativeGet(IOService*,int,uint32_t,uintptr_t *v){if(!getResult && v)*v=nativeSupported;return getResult;}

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
 static_assert(clampDepth(4)==2 && clampDepth(8)==2 && clampDepth(0x20)==2 && clampDepth(2)==2 && clampDepth(1)==1 && clampDepth(0)==0);
 static_assert(clampDepth(0x104)==0x102 && clampDepth(0x102)==0x102);
 static_assert(clampSupported(6)==2 && clampSupported(0x16)==2 && clampSupported(3)==3 && clampSupported(4)==2 && clampSupported(0x103)==0x103);
 static_assert(ControllerDepth==0x00647064 && ControllerDepthsSupported==0x00677263);
 // Installer.
 std::vector<uint8_t> image(getAttribute.offset+0x1000);
 if(argc>1){std::ifstream f(argv[1],std::ios::binary);image.assign(std::istreambuf_iterator<char>(f),{});
  for(const auto *e:{&entry,&setAttribute,&getAttribute})assert(!memcmp(image.data()+e->offset,e->prefix,sizeof(e->prefix)));}
 else for(const auto *e:{&entry,&setAttribute,&getAttribute})memcpy(image.data()+e->offset,e->prefix,sizeof(e->prefix));
 auto *root=IORegistryEntry::getRegistryRoot();
 auto install=[&](std::vector<uint8_t> b,KernelPatcher &p,bool d13=true,bool attrs=true){XE x;x.display13FramebufferRequested=d13;root->ready=-1;
  const bool ok=x.processHDMIDepth(p,0,(uintptr_t)b.data(),b.size());
  assert(ok ? x.orgTGLSetLinkConfig==(uintptr_t)b.data()+entry.offset : !x.orgTGLSetLinkConfig);
  if(ok && attrs) assert(root->ready==1 && x.orgHDMISetAttr==(uintptr_t)b.data()+setAttribute.offset && x.orgHDMIGetAttr==(uintptr_t)b.data()+getAttribute.offset);
  else assert(!x.orgHDMISetAttr && !x.orgHDMIGetAttr && (!ok || root->ready==0));
  return ok;};
 {KernelPatcher p;assert(install(image,p) && p.routed==3);}
 {KernelPatcher p;assert(install(image,p,false,false) && p.routed==1);}   // TGL backend: link config only
 for(size_t i=0;i<sizeof(entry.prefix);++i){auto b=image;b[entry.offset+i]^=1;KernelPatcher p;assert(!install(b,p,true,false)&&!p.routed);}
 for(const auto *e:{&setAttribute,&getAttribute})for(size_t i=0;i<sizeof(e->prefix);++i){
  auto b=image;b[e->offset+i]^=1;KernelPatcher p;assert(install(b,p,true,false) && p.routed==1);}
 {KernelPatcher p;p.shift=1;assert(!install(image,p,true,false)&&!p.routed);}
 {KernelPatcher p;p.attrShift=1;assert(install(image,p,true,false) && p.routed==1);}
 {KernelPatcher p;p.failCall=1;assert(!install(image,p,true,false));}
 {KernelPatcher p;p.failCall=2;assert(install(image,p,true,false) && p.routed==1);}
 {KernelPatcher p;optOut=true;assert(!install(image,p,true,false)&&!p.routed);optOut=false;}
 // Wrapper.
 XE x;XE::callbackXE=&x;x.orgTGLSetLinkConfig=reinterpret_cast<uintptr_t>(nativeSetLinkConfig);x.hdmiMask=1U<<1;
 auto run=[&](Port &port,uint32_t flags,uint32_t expected){auto c=link(flags);const auto original=c;calls=0;
  assert(XE::wrapTGLSetLinkConfig(port.bytes,c.data())==0 && calls==1 && seenPort==port.bytes);
  assert(c==original); // the caller's configuration is never written
  assert(flagsOf(seen)==expected);
  for(size_t i=0;i<ConfigBytes;++i)if(i<FlagsOffset||i>=FlagsOffset+4)assert(seen[i]==original[i]);};
 Port hdmi(1),edp(0),other(2);
 run(hdmi,Bits10,Bits8);run(hdmi,Bits10|Bits8,Bits8);run(hdmi,Bits8,Bits8);run(hdmi,0x12,0x11);
 assert(root->last[2]==1 && root->last[3]==1 && root->last[4]==0x12 && root->last[5]==0x11 && root->last[1]==3);
 run(edp,Bits10,Bits10);run(other,Bits10,Bits10);
 assert(root->last[2]==2 && root->last[3]==0 && root->last[4]==Bits10 && root->last[5]==Bits10 && root->last[1]==3);
 {Port bad(1);uint32_t wrong=5;memcpy(bad.bytes+0x120,&wrong,4);run(bad,Bits10,Bits10);}
 {Port none(1);memset(none.bytes+0x548,0,8);run(none,Bits10,Bits10);}
 {calls=0;const auto sets=root->sets;assert(XE::wrapTGLSetLinkConfig(hdmi.bytes,nullptr)==0 && calls==1 && root->sets==sets);} // native clears; nothing recorded
 // Connection attributes.
 x.orgHDMISetAttr=reinterpret_cast<uintptr_t>(nativeSet);x.orgHDMIGetAttr=reinterpret_cast<uintptr_t>(nativeGet);
 IOService tv,panel;x.hdmiFB=&tv;
 auto set=[&](IOService *fb,uint32_t a,uintptr_t v){setSeen=~uintptr_t(0);assert(XE::wrapHDMISetAttr(fb,0,a,v)==0 && setAttr==a);return setSeen;};
 assert(set(&tv,ControllerDepth,4)==2 && root->attr[0]==1 && root->attr[1]==1 && root->attr[4]==4 && root->attr[5]==2);
 assert(set(&tv,ControllerDepth,2)==2 && root->attr[0]==2 && root->attr[1]==1);
 assert(set(&tv,ControllerDepth,0x108)==0x102 && root->attr[1]==2);
 const auto before=root->attrSets;
 assert(set(&panel,ControllerDepth,4)==4 && set(nullptr,ControllerDepth,4)==4);
 assert(set(&tv,'bklt',4)==4 && root->attrSets==before);
 auto get=[&](IOService *fb,uint32_t a,uintptr_t supported,int result){nativeSupported=supported;getResult=result;uintptr_t v=0x55;
  assert(XE::wrapHDMIGetAttr(fb,0,a,&v)==result);return v;};
 assert(get(&tv,ControllerDepthsSupported,6,0)==2 && root->attr[2]==1 && root->attr[3]==1);
 assert(get(&tv,ControllerDepthsSupported,3,0)==3 && root->attr[2]==2 && root->attr[3]==1);
 assert(get(&panel,ControllerDepthsSupported,6,0)==6 && get(&tv,ControllerDepth,4,0)==4);
 assert(get(&tv,ControllerDepthsSupported,6,0xE00002C2)==0x55 && root->attr[2]==2); // failed query untouched
 {getResult=0;nativeSupported=6;assert(XE::wrapHDMIGetAttr(&tv,0,ControllerDepthsSupported,nullptr)==0);}
 puts(argc>1 ? "PASS HDMI depth: real donor entries, installer, TMDS link config and HDMI depth attributes clamped to 8 bits"
             : "PASS HDMI depth: installer (both backends, partial routes), link config and depth attributes clamped to 8 bits, others unchanged");
}
'''
code = code.replace('INSTALLER', installer).replace('WRAPPER', wrapper).replace('ATTRS', attrs)
with tempfile.TemporaryDirectory(prefix='wex-hdmi-depth-') as d:
    p = Path(d)
    (p/'test.cpp').write_text(code)
    subprocess.run(['clang++','-std=c++17','-O1','-fsanitize=address,undefined','-I'+str(r/'WhateverXe'),
                    str(p/'test.cpp'),'-o',str(p/'test')], check=True)
    subprocess.run([str(p/'test')]+sys.argv[1:], check=True)
