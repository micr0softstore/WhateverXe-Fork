// TEMPORARY live-observation diagnostic. Trial branch only: must not be promoted
// to the next-release base (AGENTS.md). Removes nothing and patches no code.
//
// Root-only sysctls for testing Gen12 workaround registers without reboots:
//   debug.wexgt_reg      register offset (GT range 0x2000..0x3FFFC, dword aligned)
//   debug.wexgt_val      read: MMIO read of wexgt_reg under render+GT forcewake
//                        write: MMIO write of the value, then read back
//   debug.wexgt_ctx      write: append (wexgt_reg, value) to the RCS per-context
//                        restore batch (for context-saved registers); read: count
//   debug.wexgt_ctxreset write: drop all appended pairs
#ifndef KERN_WEX_GT_DIAG_HPP
#define KERN_WEX_GT_DIAG_HPP
#include <sys/sysctl.h>
#include <sys/errno.h>
#include <kern/assert.h>

namespace WexGTDiag {
static void *owner;
static uintptr_t wake;           // IntelAccelerator::SafeForceWake(bool, unsigned)
static uint8_t *ctxCPU;          // CPU view of the per-context restore batch page
static uint32_t reg;
static uint32_t extra[2*12];
static unsigned extraN;
static bool registered;

// Base pairs of tglCPSPrepare's batch; keep identical to that definition.
static const uint32_t basePairs[6] {0x7304,0x02000200,0x6604,0xE0040000,0xE4F4,0x40004000};

static bool ready() {
 if(!owner || !wake)return false;
 auto o=static_cast<uint8_t *>(owner);
 const uint64_t flags=*reinterpret_cast<uint64_t *>(o+0x1190);
 return (flags&0x1800)==0x800 && *reinterpret_cast<volatile uint8_t **>(o+0x1240);
}
static void wakeSet(bool on) {
 auto w=reinterpret_cast<void (*)(void *,bool,unsigned)>(wake);
 // Same guard as XELPForceWakeIRQ::protect: the native wake path holds a
 // non-IRQ-safe spinlock, so keep same-CPU interrupts out while it runs.
 const auto prior=ml_set_interrupts_enabled(false);
 w(owner,on,5); // render | GT
 ml_set_interrupts_enabled(prior);
}
static bool access(bool write,uint32_t r,uint32_t &v) {
 if(!ready() || r<0x2000 || r>=0x40000 || (r&3))return false;
 auto bar=*reinterpret_cast<volatile uint8_t **>(static_cast<uint8_t *>(owner)+0x1240);
 wakeSet(true);
 if(write)*reinterpret_cast<volatile uint32_t *>(bar+r)=v;
 v=*reinterpret_cast<volatile uint32_t *>(bar+r);
 wakeSet(false);
 return true;
}
static void ctxRebuild() {
 if(!ctxCPU)return;
 uint32_t b[2+6+2*12+1];unsigned n=0;
 b[n++]=0;
 b[n++]=0x11000000U|(2*(3+extraN)-1);
 for(unsigned i=0;i<6;++i)b[n++]=basePairs[i];
 for(unsigned i=0;i<2*extraN;++i)b[n++]=extra[i];
 b[n++]=0x05000000;
 memcpy(ctxCPU,b,n*4);
 for(unsigned i=0;i<n*4;i+=64)asm volatile("clflush (%0)"::"r"(ctxCPU+i):"memory");
 asm volatile("mfence":::"memory");
}

static int handleReg SYSCTL_HANDLER_ARGS {
 int v=static_cast<int>(reg);
 const int e=sysctl_handle_int(oidp,&v,0,req);
 if(!e && req->newptr)reg=static_cast<uint32_t>(v);
 return e;
}
static int handleVal SYSCTL_HANDLER_ARGS {
 uint32_t v=0;
 if(!access(false,reg,v))return EIO;
 int iv=static_cast<int>(v);
 const int e=sysctl_handle_int(oidp,&iv,0,req);
 if(e || !req->newptr)return e;
 v=static_cast<uint32_t>(iv);
 return access(true,reg,v)?0:EIO;
}
static int handleCtx SYSCTL_HANDLER_ARGS {
 int iv=static_cast<int>(extraN);
 const int e=sysctl_handle_int(oidp,&iv,0,req);
 if(e || !req->newptr)return e;
 if(!ctxCPU)return ENODEV;
 if(reg<0x2000 || reg>=0x40000 || (reg&3))return EINVAL;
 if(extraN>=12)return ENOSPC;
 extra[2*extraN]=reg;extra[2*extraN+1]=static_cast<uint32_t>(iv);++extraN;
 ctxRebuild();
 return 0;
}
static int handleCtxReset SYSCTL_HANDLER_ARGS {
 int iv=0;
 const int e=sysctl_handle_int(oidp,&iv,0,req);
 if(e || !req->newptr)return e;
 extraN=0;ctxRebuild();
 return 0;
}
SYSCTL_PROC(_debug,OID_AUTO,wexgt_reg,CTLTYPE_INT|CTLFLAG_RW|CTLFLAG_LOCKED,nullptr,0,handleReg,"I","");
SYSCTL_PROC(_debug,OID_AUTO,wexgt_val,CTLTYPE_INT|CTLFLAG_RW|CTLFLAG_LOCKED,nullptr,0,handleVal,"I","");
SYSCTL_PROC(_debug,OID_AUTO,wexgt_ctx,CTLTYPE_INT|CTLFLAG_RW|CTLFLAG_LOCKED,nullptr,0,handleCtx,"I","");
SYSCTL_PROC(_debug,OID_AUTO,wexgt_ctxreset,CTLTYPE_INT|CTLFLAG_RW|CTLFLAG_LOCKED,nullptr,0,handleCtxReset,"I","");

static void attach(void *accelerator) {
 owner=accelerator;
 if(!registered) {
  registered=true;
  sysctl_register_oid(&sysctl__debug_wexgt_reg);
  sysctl_register_oid(&sysctl__debug_wexgt_val);
  sysctl_register_oid(&sysctl__debug_wexgt_ctx);
  sysctl_register_oid(&sysctl__debug_wexgt_ctxreset);
 }
 IORegistryEntry::getRegistryRoot()->setProperty("WexGTDiagReady",ready());
 IORegistryEntry::getRegistryRoot()->setProperty("WexGTDiagContextBatch",ctxCPU!=nullptr);
}
}
#endif
