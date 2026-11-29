// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/shared_state.h"

#include <cstdlib>
#include <cstring>
#include <ctime>
#include <map>
#include <memory>
#include <string>
#include <vector>

#include "base/command_line.h"
#include "base/memory/raw_ptr_exclusion.h"
#include "base/no_destructor.h"
#include "base/strings/string_split.h"
#include "base/strings/string_util.h"
#include "base/synchronization/lock.h"
#include "build/build_config.h"

#if BUILDFLAG(IS_POSIX)
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>
#include "base/posix/global_descriptors.h"
#endif

namespace kuromium {

namespace {

constexpr size_t kShmSize = ((sizeof(KuromiumSharedState) + 4095) / 4096) * 4096;

struct ShmSlot {
  int fd = -1;
  // Points to mmap() memory, not PartitionAlloc heap.
  RAW_PTR_EXCLUSION KuromiumSharedState* mapped = nullptr;

  ~ShmSlot() {
#if BUILDFLAG(IS_POSIX)
    if (mapped && mapped != MAP_FAILED) {
      munmap(mapped, kShmSize);
    }
    if (fd >= 0) {
      close(fd);
    }
#endif
  }
};

void WriteSeqlock(KuromiumSharedState* state, const KuromiumPersona& persona) {
  uint64_t gen = state->generation.load(std::memory_order_relaxed);
  state->generation.store(gen + 1, std::memory_order_release);
  std::atomic_thread_fence(std::memory_order_seq_cst);
  state->persona = persona;
  std::atomic_thread_fence(std::memory_order_seq_cst);
  state->generation.store(gen + 2, std::memory_order_release);
}

KuromiumPersona ReadSeqlock(const KuromiumSharedState* state) {
  KuromiumPersona out;
  for (int attempt = 0; attempt < 64; ++attempt) {
    uint64_t g1 = state->generation.load(std::memory_order_acquire);
    if (g1 & 1ULL) {
      continue;
    }
    out = state->persona;
    std::atomic_thread_fence(std::memory_order_acquire);
    uint64_t g2 = state->generation.load(std::memory_order_acquire);
    if (g1 == g2) {
      return out;
    }
  }
  return out;
}

std::unique_ptr<ShmSlot> CreateWritableSlot(const KuromiumPersona& initial) {
  auto slot = std::make_unique<ShmSlot>();
#if BUILDFLAG(IS_LINUX)
  int fd = static_cast<int>(syscall(SYS_memfd_create, "kuromium_persona", 0));
  if (fd >= 0 && ftruncate(fd, static_cast<off_t>(kShmSize)) == 0) {
    void* mem = mmap(nullptr, kShmSize, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (mem != MAP_FAILED) {
      slot->fd = fd;
      slot->mapped = new (mem) KuromiumSharedState();
      WriteSeqlock(slot->mapped, initial);
      return slot;
    }
    close(fd);
  }
#endif
  // Fallback in-process storage if memfd_create is unavailable.
  slot->mapped = new KuromiumSharedState();
  WriteSeqlock(slot->mapped, initial);
  return slot;
}

struct BrowserRegistry {
  base::Lock lock;
  bool initialized = false;
  std::unique_ptr<ShmSlot> default_slot;
  std::map<const void*, std::unique_ptr<ShmSlot>> contexts;
  std::map<int, const void*> child_to_context;
};

BrowserRegistry& GetRegistry() {
  static base::NoDestructor<BrowserRegistry> registry;
  return *registry;
}

std::string ExtractPrimaryLanguage(std::string_view languages) {
  size_t comma = languages.find(',');
  std::string_view first =
      (comma == std::string_view::npos) ? languages : languages.substr(0, comma);
  while (!first.empty() && first.front() == ' ') first.remove_prefix(1);
  while (!first.empty() && first.back() == ' ') first.remove_suffix(1);
  return first.empty() ? std::string("en-US") : std::string(first);
}

void ScrubSensitiveCommandLineSwitches(base::CommandLine* cmd,
                                       const KuromiumPersona& persona) {
  if (!cmd) return;
  // Remove Playwright/Puppeteer automation-revealing switches.
  cmd->RemoveSwitch("enable-automation");
  cmd->RemoveSwitch("user-agent");
  cmd->RemoveSwitch("disable-ipc-flooding-protection");
  cmd->RemoveSwitch("disable-popup-blocking");
  if (persona.enabled && persona.scrollbar_width > 0) {
    cmd->RemoveSwitch("hide-scrollbars");
  }
  if (persona.hardware_gpu_mode) {
    cmd->RemoveSwitch("enable-unsafe-swiftshader");
    cmd->RemoveSwitch("use-webgpu-adapter");
  }

  // Strip ThirdPartyStoragePartitioning / AutomationControlled from
  // --disable-features so Rebrowser storagePartitioning check passes cleanly.
  if (cmd->HasSwitch("disable-features")) {
    std::string raw = cmd->GetSwitchValueASCII("disable-features");
    std::vector<std::string> parts = base::SplitString(
        raw, ",", base::TRIM_WHITESPACE, base::SPLIT_WANT_NONEMPTY);
    std::vector<std::string> kept;
    kept.reserve(parts.size());
    for (const std::string& f : parts) {
      if (f == "ThirdPartyStoragePartitioning" ||
          f == "AutomationControlled" ||
          f == "ImprovedCookieControls") {
        continue;
      }
      kept.push_back(f);
    }
    cmd->RemoveSwitch("disable-features");
    if (!kept.empty()) {
      cmd->AppendSwitchASCII("disable-features", base::JoinString(kept, ","));
    }
  }

  std::vector<std::string> to_remove;
  for (const auto& [name, val] : cmd->GetSwitches()) {
    if (name.rfind("kuromium-", 0) == 0 || name.rfind("uxr-", 0) == 0 ||
        name.rfind("fingerprint", 0) == 0) {
      to_remove.push_back(name);
    }
  }
  for (const auto& name : to_remove) {
    cmd->RemoveSwitch(name);
  }
}

const KuromiumSharedState* TryMapChildSharedState() {
#if BUILDFLAG(IS_POSIX)
  static const KuromiumSharedState* const kMappedChild = []() -> const KuromiumSharedState* {
    int fd = base::GlobalDescriptors::GetInstance()->MaybeGet(kPersonaDescriptorKey);
    if (fd < 0) {
      return nullptr;
    }
    void* mem = mmap(nullptr, kShmSize, PROT_READ, MAP_SHARED, fd, 0);
    if (mem == MAP_FAILED) {
      return nullptr;
    }
    const auto* state = reinterpret_cast<const KuromiumSharedState*>(mem);
    if (state->persona.magic != KuromiumPersona::kMagic) {
      munmap(mem, kShmSize);
      return nullptr;
    }
    return state;
  }();
  return kMappedChild;
#else
  return nullptr;
#endif
}

}  // namespace

void InitBrowserPersona(base::CommandLine* cmd) {
  auto& reg = GetRegistry();
  base::AutoLock guard(reg.lock);
  if (reg.initialized) {
    return;
  }

  KuromiumPersona persona =
      cmd ? BuildPersonaFromCommandLine(*cmd) : BuildDefaultPersona(77889911ULL);

  // Set process TZ and primary locale on tick 0 so Browser + Zygote-forked
  // Renderers/Workers inherit exact timezone and ICU/Intl locale coherence.
#if BUILDFLAG(IS_POSIX)
  if (persona.enabled && !persona.Timezone().empty()) {
    std::string tz(persona.Timezone());
    setenv("TZ", tz.c_str(), 1);
    tzset();
  }
  if (persona.enabled && !persona.Languages().empty()) {
    std::string primary = ExtractPrimaryLanguage(persona.Languages());
    if (cmd && !cmd->HasSwitch("lang")) {
      cmd->AppendSwitchASCII("lang", primary);
    }
    std::string posix_loc = primary;
    for (char& c : posix_loc) {
      if (c == '-') c = '_';
    }
    posix_loc += ".UTF-8";
    setenv("LANG", posix_loc.c_str(), 1);
    setenv("LC_ALL", posix_loc.c_str(), 1);
  }
#endif

  reg.default_slot = CreateWritableSlot(persona);
  reg.initialized = true;

  ScrubSensitiveCommandLineSwitches(cmd, persona);
}

int GetShmFdForContext(const void* context_key) {
  auto& reg = GetRegistry();
  base::AutoLock guard(reg.lock);
  if (!reg.initialized) {
    KuromiumPersona p = BuildDefaultPersona(77889911ULL);
    reg.default_slot = CreateWritableSlot(p);
    reg.initialized = true;
  }
  if (context_key != nullptr) {
    auto it = reg.contexts.find(context_key);
    if (it != reg.contexts.end() && it->second && it->second->fd >= 0) {
      return it->second->fd;
    }
  }
  return reg.default_slot ? reg.default_slot->fd : -1;
}

void BindChildProcessToContext(int child_process_id, const void* context_key) {
  auto& reg = GetRegistry();
  base::AutoLock guard(reg.lock);
  if (!reg.initialized) {
    const base::CommandLine* cmd = base::CommandLine::ForCurrentProcess();
    KuromiumPersona p =
        cmd ? BuildPersonaFromCommandLine(*cmd) : BuildDefaultPersona(77889911ULL);
    reg.default_slot = CreateWritableSlot(p);
    reg.initialized = true;
  }
  if (context_key == nullptr) {
    reg.child_to_context.erase(child_process_id);
  } else {
    // Give each BrowserContext its own isolated memfd cloned from the default
    // Persona so live per-context Kuromium.setPersona / onRestore never bleeds
    // across contexts even for already-running renderers.
    if (reg.contexts.find(context_key) == reg.contexts.end()) {
      KuromiumPersona base_p = ReadSeqlock(reg.default_slot->mapped);
      reg.contexts.emplace(context_key, CreateWritableSlot(base_p));
    }
    reg.child_to_context[child_process_id] = context_key;
  }
}

int GetShmFdForChildProcess(int child_process_id) {
  auto& reg = GetRegistry();
  base::AutoLock guard(reg.lock);
  if (!reg.initialized) {
    KuromiumPersona p = BuildDefaultPersona(77889911ULL);
    reg.default_slot = CreateWritableSlot(p);
    reg.initialized = true;
  }
  auto it = reg.child_to_context.find(child_process_id);
  if (it != reg.child_to_context.end()) {
    auto ctx_it = reg.contexts.find(it->second);
    if (ctx_it != reg.contexts.end() && ctx_it->second &&
        ctx_it->second->fd >= 0) {
      return ctx_it->second->fd;
    }
  }
  return reg.default_slot ? reg.default_slot->fd : -1;
}

void SetContextPersona(const void* context_key, const KuromiumPersona& persona) {
  auto& reg = GetRegistry();
  base::AutoLock guard(reg.lock);
  if (!reg.initialized) {
    reg.default_slot = CreateWritableSlot(persona);
    reg.initialized = true;
    if (context_key == nullptr) return;
  }
  if (context_key == nullptr) {
    WriteSeqlock(reg.default_slot->mapped, persona);
    for (auto& [k, slot] : reg.contexts) {
      if (slot && slot->mapped) {
        WriteSeqlock(slot->mapped, persona);
      }
    }
    return;
  }
  auto it = reg.contexts.find(context_key);
  if (it == reg.contexts.end()) {
    reg.contexts.emplace(context_key, CreateWritableSlot(persona));
  } else {
    WriteSeqlock(it->second->mapped, persona);
  }
}

KuromiumPersona GetContextPersona(const void* context_key) {
  auto& reg = GetRegistry();
  base::AutoLock guard(reg.lock);
  if (!reg.initialized) {
    const base::CommandLine* cmd = base::CommandLine::ForCurrentProcess();
    KuromiumPersona p =
        cmd ? BuildPersonaFromCommandLine(*cmd) : BuildDefaultPersona(77889911ULL);
    reg.default_slot = CreateWritableSlot(p);
    reg.initialized = true;
  }
  if (context_key != nullptr) {
    auto it = reg.contexts.find(context_key);
    if (it != reg.contexts.end() && it->second) {
      return ReadSeqlock(it->second->mapped);
    }
  }
  return ReadSeqlock(reg.default_slot->mapped);
}

void RemoveContextPersona(const void* context_key) {
  if (!context_key) return;
  auto& reg = GetRegistry();
  base::AutoLock guard(reg.lock);
  reg.contexts.erase(context_key);
}

KuromiumPersona ReseedContextPersona(const void* context_key, uint64_t new_seed) {
  auto& reg = GetRegistry();
  base::AutoLock guard(reg.lock);
  if (!reg.initialized) {
    reg.default_slot = CreateWritableSlot(BuildDefaultPersona(new_seed));
    reg.initialized = true;
    return ReadSeqlock(reg.default_slot->mapped);
  }

  ShmSlot* slot = reg.default_slot.get();
  if (context_key != nullptr) {
    auto it = reg.contexts.find(context_key);
    if (it != reg.contexts.end()) {
      slot = it->second.get();
    }
  }
  KuromiumPersona p = ReadSeqlock(slot->mapped);
  ReseedPersona(&p, new_seed);
  ApplyOsPresetToPersona(&p, p.OsFamily(), p.seed);
  WriteSeqlock(slot->mapped, p);
  if (context_key == nullptr) {
    for (auto& [k, ctx_slot] : reg.contexts) {
      if (ctx_slot && ctx_slot->mapped) {
        WriteSeqlock(ctx_slot->mapped, p);
      }
    }
  }
  return p;
}

KuromiumPersona GetPersona() {
  // Fast path for child processes (Renderer / Worker / GPU / Network):
  // thread-local generation cache keeps repeated getter calls at ~1ns
  // (stock cost parity) while staying immediately coherent on live updates.
  if (const KuromiumSharedState* child_state = TryMapChildSharedState()) {
    thread_local uint64_t cached_gen = ~0ULL;
    thread_local KuromiumPersona cached_persona;
    uint64_t gen = child_state->generation.load(std::memory_order_acquire);
    if ((gen & 1ULL) == 0 && gen == cached_gen) {
      return cached_persona;
    }
    KuromiumPersona fresh = ReadSeqlock(child_state);
    uint64_t gen_after = child_state->generation.load(std::memory_order_acquire);
    if ((gen_after & 1ULL) == 0) {
      cached_persona = fresh;
      cached_gen = gen_after;
    } else {
      cached_gen = ~0ULL;
    }
    return fresh;
  }

  // Browser process (or fallback): read from BrowserRegistry default slot.
  auto& reg = GetRegistry();
  base::AutoLock guard(reg.lock);
  if (!reg.initialized) {
    const base::CommandLine* cmd = base::CommandLine::ForCurrentProcess();
    KuromiumPersona p =
        cmd ? BuildPersonaFromCommandLine(*cmd) : BuildDefaultPersona(77889911ULL);
    reg.default_slot = CreateWritableSlot(p);
    reg.initialized = true;
  }
  return ReadSeqlock(reg.default_slot->mapped);
}

uint64_t GetPersonaGeneration() {
  if (const KuromiumSharedState* child_state = TryMapChildSharedState()) {
    return child_state->generation.load(std::memory_order_acquire);
  }
  auto& reg = GetRegistry();
  base::AutoLock guard(reg.lock);
  if (!reg.initialized || !reg.default_slot || !reg.default_slot->mapped) {
    return 0;
  }
  return reg.default_slot->mapped->generation.load(std::memory_order_acquire);
}

}  // namespace kuromium
