// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_TAB_LIFECYCLE_H_
#define COMPONENTS_KUROMIUM_TAB_LIFECYCLE_H_

#include <string>
#include <string_view>

#include "base/functional/function_ref.h"
#include "base/values.h"
#include "components/kuromium/kuromium_export.h"

namespace kuromium {

// Real-Chrome tab lifecycle (opt-in with --kuromium-strip-automation-lifecycle,
// which also drops Playwright's throttling/backgrounding/bfcache switches).
// When enabled:
// - Emulation.setFocusEmulationEnabled is acknowledged but not applied:
//   Chromium implements it as a visible capturer that keeps every page
//   "visible" and focused, so background tabs could never be hidden,
//   throttled or frozen. Visibility and focus then come from the browser's own
//   tab strip and window activation only.
// - Each BrowserContext (one identity, one desktop) has one foreground window:
//   activating a window deactivates that context's other windows and
//   uncovers it; minimizing a window forgets its page focus (Windows restores
//   a minimized Chrome window without refocusing the page).
KUROMIUM_EXPORT bool NativeTabLifecycleEnabled();
KUROMIUM_EXPORT void SetNativeTabLifecycleEnabled(bool enabled);

// True when |method| must be answered with an empty result without reaching
// Chromium's handler.
KUROMIUM_EXPORT bool ShouldSwallowCdpMethod(std::string_view method);

// Desktop window states a person's Chrome window goes through on Windows.
enum class WindowState {
  kActive,     // foreground window
  kInactive,   // another application is in the foreground; Chrome uncovered
  kOccluded,   // another application's window fully covers Chrome
  kMinimized,  // minimized to the taskbar
};

// Implemented by the browser embedder (components/kuromium:browser), which
// owns windows and the performance manager. |web_contents| is a
// content::WebContents*; a window is addressed through one of its tabs.
// Methods return an error message, or "" on success.
class KUROMIUM_EXPORT TabLifecycleDelegate {
 public:
  virtual ~TabLifecycleDelegate() = default;
  virtual std::string SetWindowState(void* web_contents, WindowState state) = 0;
  // Casts or releases the same performance-manager freezing vote Chrome casts
  // for the tabs of a collapsed tab group. The page is frozen only once
  // Chrome's own policy allows it (hidden for 5 min, not audible, no WebRTC,
  // Web Locks, ...), and unfrozen when it becomes visible.
  virtual std::string SetFreezingVote(void* web_contents, bool vote) = 0;
  virtual void Describe(void* web_contents, base::DictValue* out) = 0;
  // A system dialog (the Windows Hello prompt) over the window holding the
  // frame took the foreground (|shown|), or closed and gave it back.
  virtual void SetSystemDialog(int child_id,
                               int frame_routing_id,
                               bool shown) = 0;
};

KUROMIUM_EXPORT void SetTabLifecycleDelegate(TabLifecycleDelegate* delegate);

// Real-lifecycle mode only (elsewhere Playwright's focus emulation keeps every
// page focused): the window of the frame loses the foreground while a system
// dialog is shown (the page gets `blur`, stays visible) and gets it back when
// the dialog closes.
KUROMIUM_EXPORT void NotifySystemDialog(int child_id,
                                        int frame_routing_id,
                                        bool shown);

// Resolves a CDP targetId ("" = the session's own target) to a
// content::WebContents* the session may control, or nullptr. A window is
// addressed through any of its tabs; Browser.getWindowForTarget maps a tab to
// its window id when a caller needs one.
using WebContentsResolver = base::FunctionRef<void*(std::string_view)>;

// Handles Kuromium.setWindowState {state, targetId?},
// Kuromium.setFreezingVote {vote, targetId?} and Kuromium.getTabLifecycle
// {targetId?}. All three answer with the same snapshot of the addressed tab.
// Returns true and writes a complete CDP JSON response if the message was one
// of them.
KUROMIUM_EXPORT bool MaybeHandleTabLifecycleCommand(
    std::string_view json_message,
    WebContentsResolver resolve_web_contents,
    std::string* json_response);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_TAB_LIFECYCLE_H_
