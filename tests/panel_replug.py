#!/usr/bin/env python3
"""Built-in panel replug after an external-display firmware boot (kern_panel_replug.hpp).

Contract. A framebuffer other than 0 that adopted boot pipe 0 (fb+0x44DE) on a
fixed-panel controller (+0xE55, boot pipe +0xD58 == 0) while framebuffer 0 has no
path is replugged once: HPD reads low for exactly that port while the donor's
hot-plug handler runs and until the adopted path is released (or a bounded
number of polls passed), then HPD is restored and the handler runs again with the
same native arguments, and only then is the panel probed. HPD is never left low.
Basis: the donor's SWInterruptHandler calls invokeHotplugHandler(1, 1) for DDI B;
allocatePath() skips pipe 0 when a built-in port exists; a physical HDMI
unplug/replug followed by a lid open lit the panel on the reporting machine.

Executes the production installer, step machine, holder/port lookup and HPD
wrapper from kern_xe.cpp. Counterexamples: each eligibility input, a port whose
DDI differs, a changed prefix byte, an offset mismatch, a failed route, the
opt-out and missing port lookup. With a donor path the exact entries are checked
in the real driver. Boundaries: Lilu routing, the donor's hot-plug handler,
IOFramebuffer/WindowServer disconnect processing, the work loop, thread calls,
the lid probe itself and the physical display.
"""
from pathlib import Path
import re, subprocess, sys, tempfile

r = Path(__file__).resolve().parents[1]
s = (r/'WhateverXe/kern_xe.cpp').read_text()

def grab(pattern):
    m = re.search(pattern, s, re.S)
    assert m, pattern
    return m.group()

installer = grab(r'bool XE::processPanelReplug\(.*?\n\}')
holder = grab(r'PanelReplug::Holder panelHolder\(\) \{.*?\n\}')
portFor = grab(r'void \*XE::panelReplugPortFor\(uint32_t ddi\) \{.*?\n\}')
step = grab(r'bool panelReplugStep\(uint8_t \*controller,uint32_t panelPaths\) \{.*?\n\}')
wrapper = grab(r'bool XE::wrapTGLIsHPDLow\(void \*port\) \{.*?\n\}')
assert s.count('processPanelReplug(patcher,index,address,size)') == 1
assert 'panelReplugStep(controller,paths)' in s

code = r'''
#include "kern_panel_replug.hpp"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iterator>
#include <vector>
using mach_vm_address_t=uintptr_t;
bool optOut=false;
bool checkKernelArgument(const char *a){return optOut && !strcmp(a,"-wex-no-panel-reprobe");}
template<class F,class O>F FunctionCast(F,O o){return reinterpret_cast<F>(o);}
struct KernelPatcher {
 struct RouteRequest {const char *symbol;uintptr_t *original;
  template<class F>RouteRequest(const char*s,F,uintptr_t&o):symbol(s),original(&o){}};
 unsigned routed=0;bool failRoute=false;long shift=0;
 template<class T>T solveSymbol(size_t,const char *s,uintptr_t a,size_t){
  for(const auto&e:PanelReplug::entries)if(!strcmp(s,e.symbol))return a+e.offset+shift;
  assert(false);return 0;}
 void clearError(){}
 bool routeMultipleShort(size_t,RouteRequest *rs,unsigned n,uintptr_t a,size_t z){
  if(failRoute){*rs[0].original=solveSymbol<uintptr_t>(0,rs[0].symbol,a,z);return false;} // partial route
  for(unsigned i=0;i<n;++i){++routed;assert(!strcmp(rs[i].symbol,PanelReplug::entries[PanelReplug::HPDLow].symbol));
   *rs[i].original=solveSymbol<uintptr_t>(0,rs[i].symbol,a,z);}
  return true;}
};
struct XE {
 mach_vm_address_t tglPortByDDI=0,orgTGLIsHPDLow=0,tglInvokeHotplug=0;
 bool processPanelReplug(KernelPatcher&,size_t,mach_vm_address_t,size_t);
 static bool wrapTGLIsHPDLow(void *port);
 static void *panelReplugPortFor(uint32_t ddi);
 static void panelReplugHotplug(void *controller,uint32_t ddi);
 static XE *callbackXE;
};
XE *XE::callbackXE;
XE *&callbackXE=XE::callbackXE;
INSTALLER

// Donor model: ports with their DDI at +0x120, native HPD reads, framebuffers.
alignas(8) uint8_t ports[3][0x200];
void *portByDDI(uint32_t ddi){return ddi<3 ? ports[ddi] : nullptr;}
bool physicalLow[3];
bool nativeHPDLow(void *p){for(unsigned i=0;i<3;++i)if(p==ports[i])return physicalLow[i];assert(false);return false;}
alignas(8) uint8_t holderFB[0x4B90],controllerBytes[0x1000];
struct IOService {};
// Part 1 state, as declared in kern_xe.cpp.
IOService *panelHolderFB {};
uint32_t panelHolderDDI {};
void *panelReplugPort {};
volatile bool panelReplugHPDLow {};
PanelReplug::Stage panelReplugStage {};
uint32_t panelReplugPolls {},panelReplugs {};
uint32_t panelElapsed {};
uint32_t panelReplugRecord[8] {};
// Kernel boundaries: the hot-plug handler call, the next timer, publication.
struct Call {uint32_t ddi;bool lowAtCall;bool otherLow;};
std::vector<Call> hotplugs;std::vector<uint32_t> timers;unsigned published=0;
void XE::panelReplugHotplug(void *controller,uint32_t ddi){
 assert(controller==controllerBytes);
 // What the donor's handler and its connection probe would read.
 hotplugs.push_back({ddi,XE::wrapTGLIsHPDLow(portByDDI(ddi)),
  XE::wrapTGLIsHPDLow(portByDDI(0))||XE::wrapTGLIsHPDLow(portByDDI(2))});
}
void panelReprobeAfter(uint32_t seconds){timers.push_back(seconds);panelElapsed+=seconds;}
void panelReplugPublish(){++published;}
HOLDER
PORTFOR
STEP
WRAPPER

void reset(uint32_t holderDDI){
 memset(ports,0,sizeof(ports));for(uint32_t i=0;i<3;++i)memcpy(ports[i]+0x120,&i,4);
 memset(physicalLow,0,sizeof(physicalLow));
 memset(holderFB,0,sizeof(holderFB));memset(controllerBytes,0,sizeof(controllerBytes));
 holderFB[0x44DE]=1;uint32_t one=1;memcpy(holderFB+0x49E8,&one,4);
 controllerBytes[0xE55]=1;uint32_t pipe=0;memcpy(controllerBytes+0xD58,&pipe,4);
 panelHolderFB=reinterpret_cast<IOService*>(holderFB);panelHolderDDI=holderDDI;
 panelReplugPort=nullptr;panelReplugHPDLow=false;panelReplugStage={};panelReplugPolls=0;panelReplugs=0;
 panelElapsed=PanelReplug::EarlyDelay; // the first fire
 memset(panelReplugRecord,0,sizeof(panelReplugRecord));
 hotplugs.clear();timers.clear();published=0;
}
void release(){memset(holderFB+0x49E8,0,4);holderFB[0x44DE]=0;}

int main(int argc,char **argv){
 using namespace PanelReplug;
 // Header logic.
 static_assert(nativeMode(1)==1 && !nativeMode(0) && !nativeMode(2) && !nativeMode(3));
 const Holder h{true,1,true,1};
 assert(eligible(0,true,0,h));
 assert(!eligible(1,true,0,h) && !eligible(0,false,0,h) && !eligible(0,true,1,h) && !eligible(0,true,0xFFFF,h));
 assert(!eligible(0,true,0,Holder{false,1,true,1}) && !eligible(0,true,0,Holder{true,1,false,1}));
 assert(!eligible(0,true,0,Holder{true,1,true,0}) && !eligible(0,true,0,Holder{true,0,true,1}) && !eligible(0,true,0,Holder{true,3,true,1}));
 assert(released(Holder{true,1,false,0}) && !released(Holder{true,1,true,0}) && !released(Holder{true,1,false,1}));
 assert(next(Stage::Idle,true,false,0)==Action::Unplug && next(Stage::Idle,false,true,0)==Action::Probe);
 for(uint32_t p=0;p<MaxPolls;++p)assert(next(Stage::Unplugged,false,false,p)==Action::Wait);
 assert(next(Stage::Unplugged,false,false,MaxPolls)==Action::Replug && next(Stage::Unplugged,false,true,0)==Action::Replug);
 assert(next(Stage::Replugged,true,false,0)==Action::Unplug && next(Stage::Replugged,false,true,0)==Action::Probe);
 static_assert(EarlyDelay<LateReplug && replugDue(0,EarlyDelay) && !replugDue(1,LateReplug-1) && replugDue(1,LateReplug));
 static_assert(!replugDue(MaxReplugs,1000) && MaxReplugs==2);
 static_assert(nextCheckpoint(0)==30 && nextCheckpoint(19)==30 && nextCheckpoint(30)==60 && nextCheckpoint(60)==120 && !nextCheckpoint(120));

 // Production installer on a synthetic image (or the real driver).
 std::vector<uint8_t> image(MinimumImage+0x100);
 if(argc>1){std::ifstream f(argv[1],std::ios::binary);image.assign(std::istreambuf_iterator<char>(f),{});}
 for(const auto&e:entries){if(argc>1)assert(!memcmp(image.data()+e.offset,e.prefix,sizeof(e.prefix)));
  else memcpy(image.data()+e.offset,e.prefix,sizeof(e.prefix));}
 auto install=[&](std::vector<uint8_t> b,KernelPatcher &p,bool port){XE x;x.tglPortByDDI=port?0x1000:0;
  const bool ok=x.processPanelReplug(p,0,(uintptr_t)b.data(),b.size());
  if(ok)assert(x.orgTGLIsHPDLow==(uintptr_t)b.data()+entries[HPDLow].offset && x.tglInvokeHotplug==(uintptr_t)b.data()+entries[Hotplug].offset);
  else assert(!x.orgTGLIsHPDLow && !x.tglInvokeHotplug);
  return ok;};
 {KernelPatcher p;assert(install(image,p,true) && p.routed==1);}
 for(const auto&e:entries)for(size_t i=0;i<sizeof(e.prefix);++i){auto b=image;b[e.offset+i]^=1;KernelPatcher p;assert(!install(b,p,true)&&!p.routed);}
 {KernelPatcher p;p.shift=1;assert(!install(image,p,true)&&!p.routed);}
 {KernelPatcher p;p.failRoute=true;assert(!install(image,p,true));}
 {KernelPatcher p;assert(!install(image,p,false)&&!p.routed);}
 {KernelPatcher p;optOut=true;assert(!install(image,p,true)&&!p.routed);optOut=false;}
 {KernelPatcher p;assert(!install(std::vector<uint8_t>(image.begin(),image.begin()+MinimumImage-1),p,true));}

 // Production sequence: holder on DDI 1, the donor releases its path at poll 2.
 XE x;callbackXE=&x;x.orgTGLIsHPDLow=reinterpret_cast<uintptr_t>(nativeHPDLow);x.tglInvokeHotplug=1;
 x.tglPortByDDI=reinterpret_cast<uintptr_t>(portByDDI);
 reset(1);
 assert(panelReplugStep(controllerBytes,0));
 assert(hotplugs.size()==1 && hotplugs[0].ddi==1 && hotplugs[0].lowAtCall && !hotplugs[0].otherLow);
 assert(panelReplugPort==ports[1] && timers.back()==1 && panelReplugRecord[1]==1 && panelReplugRecord[2]==1);
 assert(panelReplugStep(controllerBytes,0) && panelReplugStep(controllerBytes,0) && hotplugs.size()==1);
 assert(XE::wrapTGLIsHPDLow(ports[1]) && !XE::wrapTGLIsHPDLow(ports[0]));
 release();
 assert(panelReplugStep(controllerBytes,0));
 assert(hotplugs.size()==2 && hotplugs[1].ddi==1 && !hotplugs[1].lowAtCall && !hotplugs[1].otherLow);
 assert(timers.back()==5 && panelReplugPolls==2 && panelReplugRecord[4]==0 && panelReplugRecord[5]==0);
 assert(!XE::wrapTGLIsHPDLow(ports[1]));physicalLow[1]=true;assert(XE::wrapTGLIsHPDLow(ports[1]));physicalLow[1]=false;
 assert(!panelReplugStep(controllerBytes,0) && panelReplugRecord[7]==0x80000000U);
 assert(!panelReplugStep(controllerBytes,0) && hotplugs.size()==2); // never a second replug

 // The donor never releases: HPD is restored after MaxPolls. No second replug
 // before LateReplug; one more from LateReplug on; never a third.
 reset(1);
 assert(panelReplugStep(controllerBytes,0));
 for(uint32_t p=0;p<MaxPolls;++p)assert(panelReplugStep(controllerBytes,0) && panelReplugHPDLow);
 assert(panelReplugStep(controllerBytes,0) && !panelReplugHPDLow && hotplugs.size()==2 && !hotplugs[1].lowAtCall);
 assert(!XE::wrapTGLIsHPDLow(ports[1]));
 assert(panelElapsed<LateReplug && panelReplugs==1);
 assert(!panelReplugStep(controllerBytes,0) && hotplugs.size()==2); // still adopted, too early: probe only
 panelElapsed=LateReplug;
 assert(panelReplugStep(controllerBytes,0) && hotplugs.size()==3 && hotplugs[2].lowAtCall && panelReplugs==2 && panelReplugPolls==0);
 for(uint32_t p=0;p<MaxPolls;++p)assert(panelReplugStep(controllerBytes,0) && panelReplugHPDLow);
 assert(panelReplugStep(controllerBytes,0) && !panelReplugHPDLow && hotplugs.size()==4 && !hotplugs[3].lowAtCall);
 assert(!panelReplugStep(controllerBytes,0) && hotplugs.size()==4); // never a third

 // Counterexamples go straight to the panel probe without touching HPD.
 auto probeOnly=[&](void(*mutate)(),uint32_t panelPaths){reset(1);mutate();
  assert(!panelReplugStep(controllerBytes,panelPaths) && hotplugs.empty() && !panelReplugHPDLow && timers.empty());};
 probeOnly([]{},1);
 probeOnly([]{controllerBytes[0xE55]=0;},0);
 probeOnly([]{controllerBytes[0xD58]=1;},0);
 probeOnly([]{holderFB[0x44DE]=0;},0);
 probeOnly([]{memset(holderFB+0x49E8,0,4);},0);
 probeOnly([]{panelHolderFB=nullptr;},0);
 probeOnly([]{panelHolderDDI=2;},0);
 probeOnly([]{uint32_t other=7;memcpy(ports[1]+0x120,&other,4);},0);
 probeOnly([]{callbackXE->tglInvokeHotplug=0;},0);callbackXE->tglInvokeHotplug=1;
 puts(argc>1 ? "PASS panel replug: real donor entries, installer, one bounded native replug before the probe"
             : "PASS panel replug: installer, one bounded native replug before the probe, counterexamples probe only");
}
'''
code = (code.replace('INSTALLER', installer).replace('HOLDER', holder).replace('PORTFOR', portFor)
        .replace('STEP', step).replace('WRAPPER', wrapper))
with tempfile.TemporaryDirectory(prefix='wex-panel-replug-') as d:
    p = Path(d)
    (p/'test.cpp').write_text(code)
    subprocess.run(['clang++','-std=c++17','-O1','-fsanitize=address,undefined','-I'+str(r/'WhateverXe'),
                    str(p/'test.cpp'),'-o',str(p/'test')], check=True)
    subprocess.run([str(p/'test')]+sys.argv[1:], check=True)
