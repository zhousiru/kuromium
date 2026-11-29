// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_SHARED_STATE_H_
#define COMPONENTS_KUROMIUM_SHARED_STATE_H_

#include <atomic>
#include <cstdint>

#include "components/kuromium/kuromium_export.h"
#include "components/kuromium/persona.h"

namespace base {
class CommandLine;
}

namespace kuromium {

// Embedder-reserved POSIX GlobalDescriptors key (well above kContentIPCDescriptorMax).
inline constexpr uint32_t kPersonaDescriptorKey = 500;

struct alignas(64) KuromiumSharedState {
  std::atomic<uint64_t> generation{0};
  KuromiumPersona persona;
};

// Browser-process initialization: builds Persona, sets process TZ for tick-0
// coherence, creates memfd shared state, and scrubs automation/fingerprint flags
// from CommandLine so they never leak to renderer /proc/<pid>/cmdline.
KUROMIUM_EXPORT void InitBrowserPersona(base::CommandLine* cmd);

// Returns the memfd for a given child process / BrowserContext key (null key =
// default browser context).
KUROMIUM_EXPORT int GetShmFdForContext(const void* context_key = nullptr);

// Thread-safe mapping from child_process_id (RenderProcessHost ID) to its
// BrowserContext key, bound on the UI thread in RenderProcessWillLaunch and
// queried on the launcher thread in GetAdditionalMappedFilesForChildProcess.
KUROMIUM_EXPORT void BindChildProcessToContext(int child_process_id,
                                              const void* context_key);
KUROMIUM_EXPORT int GetShmFdForChildProcess(int child_process_id);

// Registers or updates a per-BrowserContext Persona (creates an isolated memfd
// if needed and publishes atomically via seqlock).
KUROMIUM_EXPORT void SetContextPersona(const void* context_key,
                                      const KuromiumPersona& persona);

// Reads the Persona bound to |context_key| (or default slot if unbound).
KUROMIUM_EXPORT KuromiumPersona GetContextPersona(const void* context_key);

// Removes a destroyed BrowserContext's isolated memfd entry.
KUROMIUM_EXPORT void RemoveContextPersona(const void* context_key);

// Live re-seed (Fortress on_restore parity) — atomically updates the shared
// memory page so all attached renderers & workers observe the new persona.
KUROMIUM_EXPORT KuromiumPersona ReseedContextPersona(const void* context_key,
                                                   uint64_t new_seed);

// Lock-free, tick-0 synchronous persona read in ANY process (Browser, Renderer,
// Dedicated/Shared/Service Worker, GPU, Network).
KUROMIUM_EXPORT KuromiumPersona GetPersona();

// Fast atomic generation counter for reactive live updates (e.g. TimeZoneController
// detecting Kuromium.setPersona / onRestore without polling full struct).
KUROMIUM_EXPORT uint64_t GetPersonaGeneration();

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_SHARED_STATE_H_
