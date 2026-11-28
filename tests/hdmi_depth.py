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
setAttributeForConnection: on an HDMI connection a '\0dpd' depth above 8 bits
reaches the donor as 8 bits (other bits kept), and validateDetailedTiming: the
donor copies the display policy's chosen variant into the description
(encoding desc+0xBC, depth +0xBE, colorimetry +0xC0; V2 at desc+0x34), so after a
successful native validation on an HDMI connection: encoding becomes RGB when any
is set, depth at most 8 bits (8 bits when only deeper ones were set), and wide
colorimetry 0x100 becomes 0x80 (the policy's own RGB 8-bit variant) when narrowed.
The donor sees the caller's description unchanged; failed validations, non-HDMI
connections and short descriptions are untouched; nothing else is written.
The modeset variant (setupDisplayTiming writes the policy's choice into its output
V2 +0x88/+0x8A/+0x8C) is narrowed the same way after it returns, on HDMI only.
getAttributeForConnection is never
routed here: both backends route it, and the Display13 backend verifies its
original entry after this installer (a second route left the framebuffer
unstarted). Its wrapper calls the helper that makes '\0grc' report no deep depths
(8 bits stays offered), only while the depth route is installed. Other attributes,
non-HDMI connections and failed queries pass unchanged. The depth route is not
installed with the TGL backend, on a prefix mismatch or a failed route, which
leaves the link-config route in place.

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
attrs = grab(r'static uint32_t hdmiDepthAttr\[6\] \{\};.*?void XE::hdmiDepthSupported\(.*?\n\}')
assert not re.search(r'\bgetAttribute\b|getAttributeForConnectionEijPm',installer)  # never routed here
assert s.count('processHDMIDepth(patcher,index,address,size)') == 1
# The common installer runs before the framebuffer backends, which verify the
# original entries of the functions they route. A function routed here must not
# be one a backend verifies or routes (a second getAttributeForConnection route
# made the Display13 backend refuse to start the framebuffer).
# Routed by the common installers (processHDMIDepth, processPanelReplug); called
# functions such as invokeHotplugHandler stay untouched and may be backend-routed.
headers = ((r/'WhateverXe/kern_hdmi_depth.hpp').read_text() + (r/'WhateverXe/kern_panel_replug.hpp').read_text() +
           (r/'WhateverXe/kern_flip_guard.hpp').read_text())
called = {'__ZN31AppleIntelFramebufferController20invokeHotplugHandlerEjN14AppleIntelPort8PortModeE'}
common = set(re.findall(r'"(__Z\w+)"', headers)) - called
assert {'__ZN14AppleIntelPort13setLinkConfigEP18AGDCDPLinkConfig_t','__ZN21AppleIntelFramebuffer25setAttributeForConnectionEijm',
        '__ZN14AppleIntelPort8isHPDLowEv','__ZN21AppleIntelFramebuffer22validateDetailedTimingEPvy',
        '__ZN21AppleIntelFramebuffer18setupDisplayTimingEPK29IODetailedTimingInformationV2PS0_',
        '__ZN21AppleIntelFramebuffer10logFBStateEP30IOAccelDisplayPipeTransaction2P19FlipTransactionArgs'} == common, common
# Shared on purpose: tglInstallSonomaSurfaceABI resolves logFBState and patches one
# interior instruction (0x3A029, flip-history surface ID); the flip guard only
# replaces the entry (0x39FBA). Any other overlap fails.
interior = {'__ZN21AppleIntelFramebuffer10logFBStateEP30IOAccelDisplayPipeTransaction2P19FlipTransactionArgs'}
assert '{0x3A029,3,' in s and '0x39FBAU' in s
backend = set(re.findall(r'"(__Z\w+)"', s))
assert not (common - interior) & backend, (common - interior) & backend

code = r'''
#include "kern_hdmi_depth.hpp"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iterator>
#include <vector>
#include <array>
#include <algorithm>
using mach_vm_address_t=uintptr_t;
bool optOut=false;
bool checkKernelArgument(const char *a){return optOut && !strcmp(a,"-wex-hdmi-deepcolor");}
template<class F,class O>F FunctionCast(F,O o){return reinterpret_cast<F>(o);}
#define arrsize(x) (sizeof(x)/sizeof((x)[0]))
constexpr int kIOReturnUnsupportedMode=int(0xE00002D0);
struct OSObject {};struct IOService {};
struct IORegistryEntry {
 unsigned sets=0,attrSets=0;uint32_t last[6] {},attr[6] {};int ready=-1;
 static IORegistryEntry *getRegistryRoot(){static IORegistryEntry r;return &r;}
 uint32_t timing[7] {},modeset[6] {};
 void setProperty(const char *k,const void *v,unsigned n){
  if(!strcmp(k,"WEXHDMIDepthTiming")){assert(n==28);memcpy(timing,v,28);return;}
  if(!strcmp(k,"WEXHDMIDepthModeset")){assert(n==24);memcpy(modeset,v,24);return;}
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
  for(const auto *e:{&HDMIDepth::entry,&HDMIDepth::setAttribute,&HDMIDepth::validateTiming,&HDMIDepth::setupTiming})
   if(!strcmp(s,e->symbol))return a+e->offset+(e==&HDMIDepth::entry?shift:attrShift);
  assert(false);return 0;}
 void clearError(){}
 bool routeMultipleShort(size_t,RouteRequest *rs,unsigned n,uintptr_t a,size_t z){
  ++calls;for(unsigned i=0;i<n;++i)*rs[i].original=solveSymbol<uintptr_t>(0,rs[i].symbol,a,z);
  if(calls==failCall)return false;routed+=n;return true;}
};
struct XE {
 mach_vm_address_t orgTGLSetLinkConfig=0,orgHDMISetAttr=0,orgHDMIValidateTiming=0,orgHDMISetupTiming=0;
 static uint64_t wrapHDMISetupTiming(IOService *fb,const void *in,void *out);
 static int wrapHDMIValidateTiming(IOService *fb,void *description,unsigned long long size);
 bool display13FramebufferRequested=true;void *hdmiFB=nullptr;
 bool hdmiConnection(void *fb) const {return fb && fb==hdmiFB;}
 static int wrapHDMISetAttr(IOService *fb,int connect,uint32_t attribute,uintptr_t value);
 static void hdmiDepthSupported(IOService *fb,uint32_t attribute,uint32_t result,unsigned long *value);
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
uintptr_t setSeen;uint32_t setAttr;
int nativeSet(IOService*,int,uint32_t a,uintptr_t v){setAttr=a;setSeen=v;return 0;}
// Donor validation model: records what it receives, then writes the policy's
// variant (policyEnc/Bits/Col) back into the description, as 0x30456..0x3046E do.
unsigned timingCalls;int timingResult;uint16_t seenEnc,seenBits,policyEnc,policyBits,policyCol;
// Donor setupDisplayTiming model: writes the policy's choice into the output V2.
unsigned setupCalls;uint16_t modesetEnc,modesetBits,modesetCol;
uint64_t nativeSetup(IOService*,const void*,void *o){++setupCalls;
 if(o){auto b=(uint8_t*)o;memcpy(b+0x88,&modesetEnc,2);memcpy(b+0x8A,&modesetBits,2);memcpy(b+0x8C,&modesetCol,2);}return 0x1234;}
int nativeTiming(IOService*,void *d,unsigned long long){++timingCalls;
 if(d){auto b=(uint8_t*)d;memcpy(&seenEnc,b+0xBC,2);memcpy(&seenBits,b+0xBE,2);
  if(!timingResult){memcpy(b+0xBC,&policyEnc,2);memcpy(b+0xBE,&policyBits,2);memcpy(b+0xC0,&policyCol,2);}}
 return timingResult;}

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
 static_assert(TimingEncoding==0xBC && TimingBits==0xBE && TimingColorimetry==0xC0);
 static_assert(narrowColorimetry(0x100)==0x80 && narrowColorimetry(0x80)==0x80 && narrowColorimetry(0x40)==0x40);
 static_assert(clampSupported(6)==2 && clampSupported(0x16)==2 && clampSupported(3)==3 && clampSupported(4)==2 && clampSupported(0x103)==0x103);
 static_assert(ControllerDepth==0x00647064 && ControllerDepthsSupported==0x00677263);
 // Installer.
 std::vector<uint8_t> image(std::max({entry.offset,setAttribute.offset,validateTiming.offset,setupTiming.offset})+0x1000);
 if(argc>1){std::ifstream f(argv[1],std::ios::binary);image.assign(std::istreambuf_iterator<char>(f),{});
  for(const auto *e:{&entry,&setAttribute,&validateTiming,&setupTiming})assert(!memcmp(image.data()+e->offset,e->prefix,sizeof(e->prefix)));
  // setupDisplayTiming writes the policy's variant into out (r14 = rdx, prefix
  // 49 89 d6): movw 0x88/0x8a/0x8c(%r14) at both result paths.
  for(uint32_t at:{0x684a2u,0x684aeu,0x684bdu}){const uint8_t w[]={0x66,0x41,0x89,0x8e};assert(!memcmp(image.data()+at,w,4));}
  for(uint32_t at:{0x68782u,0x68793u,0x687a4u}){const uint8_t w[]={0x66,0x41,0x89,0x86};assert(!memcmp(image.data()+at,w,4));}
  assert(image[0x684a6]==ModesetEncoding && image[0x684b2]==ModesetBits && image[0x684c1]==ModesetColorimetry);
  assert(image[0x68786]==ModesetEncoding && image[0x68797]==ModesetBits && image[0x687a8]==ModesetColorimetry);
  // Description layout, from the native copy into its local V2 (0x30279):
  // movzwl desc+0xBC -> V2+0x88 (encoding), movzwl desc+0xBE -> V2+0x8A (depth).
  const uint8_t copy[]={0x41,0x0f,0xb7,0x85,0xbc,0x00,0x00,0x00,0x66,0x89,0x83,0x88,0x00,0x00,0x00,
                        0x41,0x0f,0xb7,0x85,0xbe,0x00,0x00,0x00,0x66,0x89,0x83,0x8a,0x00,0x00,0x00};
  assert(!memcmp(image.data()+0x30279,copy,sizeof(copy)));
  assert(copy[4]==TimingEncoding && copy[11]==TimingEncoding-TimingV2 && copy[19]==TimingBits && copy[26]==TimingBits-TimingV2);
  // The policy's variant written back into the description after its callback
  // (0x30452): encoding, depth and colorimetry -> desc+0xBC/+0xBE/+0xC0.
  const uint8_t back[]={0x0f,0xb7,0x45,0x98,0x66,0x41,0x89,0x85,0xbc,0x00,0x00,0x00,0x0f,0xb7,0x45,0x9a,0x66,0x41,0x89,0x85,0xbe,0x00,0x00,0x00,
                        0x0f,0xb7,0x45,0x9c,0x66,0x41,0x89,0x85,0xc0,0x00,0x00,0x00};
  assert(!memcmp(image.data()+0x30452,back,sizeof(back)));
  assert(back[8]==TimingEncoding && back[20]==TimingBits && back[32]==TimingColorimetry);}
 else for(const auto *e:{&entry,&setAttribute,&validateTiming,&setupTiming})memcpy(image.data()+e->offset,e->prefix,sizeof(e->prefix));
 auto *root=IORegistryEntry::getRegistryRoot();
 auto install=[&](std::vector<uint8_t> b,KernelPatcher &p,bool d13=true,bool attrs=true){XE x;x.display13FramebufferRequested=d13;root->ready=-1;
  const bool ok=x.processHDMIDepth(p,0,(uintptr_t)b.data(),b.size());
  assert(ok ? x.orgTGLSetLinkConfig==(uintptr_t)b.data()+entry.offset : !x.orgTGLSetLinkConfig);
  if(ok && attrs) assert(root->ready==1 && x.orgHDMISetAttr==(uintptr_t)b.data()+setAttribute.offset &&
   x.orgHDMIValidateTiming==(uintptr_t)b.data()+validateTiming.offset && x.orgHDMISetupTiming==(uintptr_t)b.data()+setupTiming.offset);
  else assert(!x.orgHDMISetAttr && !x.orgHDMIValidateTiming && !x.orgHDMISetupTiming && (!ok || root->ready==0));
  return ok;};
 {KernelPatcher p;assert(install(image,p) && p.routed==4);}
 {KernelPatcher p;assert(install(image,p,false,false) && p.routed==1);}   // TGL backend: link config only
 for(size_t i=0;i<sizeof(entry.prefix);++i){auto b=image;b[entry.offset+i]^=1;KernelPatcher p;assert(!install(b,p,true,false)&&!p.routed);}
 for(const auto *e:{&setAttribute,&validateTiming,&setupTiming})for(size_t i=0;i<sizeof(e->prefix);++i){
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
 x.orgHDMISetAttr=reinterpret_cast<uintptr_t>(nativeSet);
 IOService tv,panel;x.hdmiFB=&tv;
 auto set=[&](IOService *fb,uint32_t a,uintptr_t v){setSeen=~uintptr_t(0);assert(XE::wrapHDMISetAttr(fb,0,a,v)==0 && setAttr==a);return setSeen;};
 assert(set(&tv,ControllerDepth,4)==2 && root->attr[0]==1 && root->attr[1]==1 && root->attr[4]==4 && root->attr[5]==2);
 assert(set(&tv,ControllerDepth,2)==2 && root->attr[0]==2 && root->attr[1]==1);
 assert(set(&tv,ControllerDepth,0x108)==0x102 && root->attr[1]==2);
 const auto before=root->attrSets;
 assert(set(&panel,ControllerDepth,4)==4 && set(nullptr,ControllerDepth,4)==4);
 assert(set(&tv,'bklt',4)==4 && root->attrSets==before);
 // The backend's getAttributeForConnection wrapper passes the native result.
 auto get=[&](IOService *fb,uint32_t a,unsigned long supported,uint32_t result){unsigned long v=supported;
  XE::hdmiDepthSupported(fb,a,result,&v);return v;};
 assert(get(&tv,ControllerDepthsSupported,6,0)==2 && root->attr[2]==1 && root->attr[3]==1);
 assert(get(&tv,ControllerDepthsSupported,3,0)==3 && root->attr[2]==2 && root->attr[3]==1);
 assert(get(&panel,ControllerDepthsSupported,6,0)==6 && get(&tv,ControllerDepth,4,0)==4);
 assert(get(&tv,ControllerDepthsSupported,6,0xE00002C2)==6 && root->attr[2]==2); // failed query untouched
 XE::hdmiDepthSupported(&tv,ControllerDepthsSupported,0,nullptr);
 x.orgHDMISetAttr=0;assert(get(&tv,ControllerDepthsSupported,6,0)==6); // opt-out/no route: no clamp
 x.orgHDMISetAttr=reinterpret_cast<uintptr_t>(nativeSet);
 // Policy variants narrowed after validation (independent expectations).
 x.orgHDMIValidateTiming=reinterpret_cast<uintptr_t>(nativeTiming);
 struct Case {uint16_t enc,bits,col,encOut,bitsOut,colOut;};
 const Case hdmiCases[]={
  {2,4,0x100,1,2,0x80},   // observed: YCbCr 4:4:4 10-bit wide gamut
  {2,4,0x80,1,2,0x80},{1,4,0x100,1,2,0x80},{2,2,0x80,1,2,0x80},
  {1,2,0x80,1,2,0x80},    // RGB 8-bit: untouched
  {1,2,0x100,1,2,0x100},  // not narrowed: colorimetry untouched
  {0,0,0,0,0,0},{5,0,0x40,1,0,0x40},{1,1,0x80,1,1,0x80}};
 auto timing=[&](IOService *fb,const Case &k,int result=0,unsigned long long size=0xCC){
  std::vector<uint8_t> d(0xCC,0x5A);const uint16_t zero=0,range=2;
  memcpy(d.data()+0xBC,&zero,2);memcpy(d.data()+0xBE,&zero,2);memcpy(d.data()+0xC2,&range,2);
  policyEnc=k.enc;policyBits=k.bits;policyCol=k.col;timingResult=result;timingCalls=0;
  assert(XE::wrapHDMIValidateTiming(fb,d.data(),size)==result && timingCalls==1 && !seenEnc && !seenBits);
  uint16_t e,b,c,r;memcpy(&e,d.data()+0xBC,2);memcpy(&b,d.data()+0xBE,2);memcpy(&c,d.data()+0xC0,2);memcpy(&r,d.data()+0xC2,2);
  for(size_t i=0;i<d.size();++i)if(i<0xBC||i>=0xC4)assert(d[i]==0x5A); // nothing outside the variant fields
  assert(r==2);
  return std::array<uint16_t,3>{e,b,c};};
 unsigned narrowed=0;
 for(const auto &k:hdmiCases){
  const auto o=timing(&tv,k);
  assert(o[0]==k.encOut && o[1]==k.bitsOut && o[2]==k.colOut);
  if(k.enc!=k.encOut||k.bits!=k.bitsOut)++narrowed;
 }
 assert(root->timing[1]==arrsize(hdmiCases) && root->timing[2]==narrowed);
 assert(root->timing[3]==(1U|(1U<<16)) && root->timing[4]==(1U|(1U<<16)) && root->timing[5]==(0x80U|(0x80U<<16)));
 {auto o=timing(&panel,Case{2,4,0x100});assert(o[0]==2 && o[1]==4 && o[2]==0x100 && root->timing[6]==1);} // not HDMI
 {auto o=timing(nullptr,Case{2,4,0x100});assert(o[0]==2 && o[1]==4 && root->timing[6]==2);}
 {auto o=timing(&tv,Case{2,4,0x100},int(0xE00002C2));assert(!o[0] && !o[1]);} // failed validation: untouched
 {std::vector<uint8_t> d(0xCC,0x5A);const uint16_t e=2,b=4,c=0x100;memcpy(d.data()+0xBC,&e,2);memcpy(d.data()+0xBE,&b,2);memcpy(d.data()+0xC0,&c,2);
  const auto before=d;timingResult=int(0xE00002C2);timingCalls=0;
  assert(XE::wrapHDMIValidateTiming(&tv,d.data(),0xCC)==timingResult && timingCalls==1 && d==before);} // even with deep values present
 {timing(&tv,Case{1,2,0x100});assert(root->timing[5]==(0x100U|(0x100U<<16)));} // RGB 8-bit wide: recorded and kept as is
 // Modeset output timing (independent expectations; V2 offsets).
 x.orgHDMISetupTiming=reinterpret_cast<uintptr_t>(nativeSetup);
 auto modeset=[&](IOService *fb,uint16_t e,uint16_t b,uint16_t c){
  std::vector<uint8_t> o(0xCC,0x5A),in(0xCC,0x11);modesetEnc=e;modesetBits=b;modesetCol=c;setupCalls=0;
  const auto inBefore=in;
  assert(XE::wrapHDMISetupTiming(fb,in.data(),o.data())==0x1234 && setupCalls==1 && in==inBefore);
  for(size_t i=0;i<o.size();++i)if(i<0x88||i>=0x8E)assert(o[i]==0x5A);
  uint16_t oe,ob,oc;memcpy(&oe,o.data()+0x88,2);memcpy(&ob,o.data()+0x8A,2);memcpy(&oc,o.data()+0x8C,2);
  return std::array<uint16_t,3>{oe,ob,oc};};
 {auto o=modeset(&tv,2,4,0x100);assert(o[0]==1 && o[1]==2 && o[2]==0x80);}   // observed: YCbCr 10-bit wide -> RGB 8-bit
 assert(root->modeset[1]==1 && root->modeset[2]==1 && root->modeset[3]==(2U|(4U<<16)) && root->modeset[4]==(1U|(2U<<16)) && root->modeset[5]==(0x100U|(0x80U<<16)));
 {auto o=modeset(&tv,1,2,0x80);assert(o[0]==1 && o[1]==2 && o[2]==0x80 && root->modeset[2]==1);} // already RGB 8-bit
 {auto o=modeset(&tv,1,2,0x100);assert(o[2]==0x100);}                        // not narrowed: colorimetry kept
 {auto o=modeset(&panel,2,4,0x100);assert(o[0]==2 && o[1]==4 && o[2]==0x100);} // not HDMI
 setupCalls=0;assert(XE::wrapHDMISetupTiming(&tv,nullptr,nullptr)==0x1234 && setupCalls==1);
 static_assert(narrow(Variant{2,4,0x100}).encoding==1 && narrow(Variant{2,4,0x100}).bits==2 && narrow(Variant{2,4,0x100}).colorimetry==0x80);
 static_assert(narrow(Variant{1,2,0x100}).colorimetry==0x100 && narrow(Variant{0,0,0}).encoding==0);
 {auto o=timing(&tv,Case{2,4,0x100},0,0xC1);assert(o[0]==2 && o[1]==4 && o[2]==0x100);}           // short: untouched
 timingCalls=0;assert(XE::wrapHDMIValidateTiming(&tv,nullptr,0xCC)==0 && timingCalls==1);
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
