// Copyright 2026 Kuromium Authors. All rights reserved.
//
// Browser-side TabLifecycleDelegate: window states through the same aura/views
// paths a desktop window manager drives (widget activation, native window
// occlusion, minimize), and freezing through the performance manager's
// FreezingVote, the mechanism Chrome uses for tabs in a collapsed tab group.

#include "components/kuromium/tab_lifecycle_browser.h"

#include <algorithm>
#include <optional>
#include <set>
#include <vector>

#include "base/auto_reset.h"
#include "base/memory/weak_ptr.h"
#include "base/no_destructor.h"
#include "base/task/sequenced_task_runner.h"
#include "components/kuromium/tab_lifecycle.h"
#include "components/performance_manager/public/freezing/cannot_freeze_reason.h"
#include "components/performance_manager/public/freezing/freezing.h"
#include "components/performance_manager/public/graph/page_node.h"
#include "components/performance_manager/public/performance_manager.h"
#include "base/functional/bind.h"
#include "content/public/browser/browser_context.h"
#include "content/public/browser/render_frame_host.h"
#include "content/public/browser/render_view_host.h"
#include "content/public/browser/render_widget_host.h"
#include "content/public/browser/render_widget_host_iterator.h"
#include "content/public/browser/web_contents.h"
#include "content/public/browser/web_contents_user_data.h"
#include "content/public/browser/visibility.h"
#include "third_party/skia/include/core/SkRegion.h"
#include "ui/aura/window.h"
#include "ui/aura/window_tree_host.h"
#include "ui/views/focus/focus_manager.h"
#include "ui/views/focus/native_view_focus_manager.h"
#include "ui/views/widget/widget.h"
#include "ui/views/widget/widget_observer.h"

namespace kuromium {

namespace {

// Holds the freezing vote for one WebContents; dies with it.
class FreezingVoteHolder
    : public content::WebContentsUserData<FreezingVoteHolder> {
 public:
  ~FreezingVoteHolder() override = default;
  std::optional<performance_manager::freezing::FreezingVote> vote;

 private:
  explicit FreezingVoteHolder(content::WebContents* contents)
      : content::WebContentsUserData<FreezingVoteHolder>(*contents) {}
  friend class content::WebContentsUserData<FreezingVoteHolder>;
  WEB_CONTENTS_USER_DATA_KEY_DECL();
};

WEB_CONTENTS_USER_DATA_KEY_IMPL(FreezingVoteHolder);

const char* VisibilityName(content::Visibility v) {
  switch (v) {
    case content::Visibility::VISIBLE:
      return "visible";
    case content::Visibility::OCCLUDED:
      return "occluded";
    case content::Visibility::HIDDEN:
      return "hidden";
  }
  return "unknown";
}

// Every top-level window that hosts a tab of |context|.
std::set<views::Widget*> BrowserWidgetsOf(content::BrowserContext* context) {
  std::set<views::Widget*> widgets;
  std::unique_ptr<content::RenderWidgetHostIterator> it =
      content::RenderWidgetHost::GetRenderWidgetHosts();
  while (content::RenderWidgetHost* rwh = it->GetNextHost()) {
    content::RenderViewHost* rvh = content::RenderViewHost::From(rwh);
    content::WebContents* contents =
        rvh ? content::WebContents::FromRenderViewHost(rvh) : nullptr;
    if (!contents || contents->GetBrowserContext() != context) {
      continue;
    }
    aura::Window* top = contents->GetTopLevelNativeWindow();
    if (views::Widget* w =
            top ? views::Widget::GetWidgetForNativeWindow(top) : nullptr) {
      widgets.insert(w);
    }
  }
  return widgets;
}

content::BrowserContext* BrowserContextOf(views::Widget* widget) {
  std::unique_ptr<content::RenderWidgetHostIterator> it =
      content::RenderWidgetHost::GetRenderWidgetHosts();
  while (content::RenderWidgetHost* rwh = it->GetNextHost()) {
    content::RenderViewHost* rvh = content::RenderViewHost::From(rwh);
    content::WebContents* contents =
        rvh ? content::WebContents::FromRenderViewHost(rvh) : nullptr;
    if (contents &&
        contents->GetTopLevelNativeWindow() == widget->GetNativeWindow()) {
      return contents->GetBrowserContext();
    }
  }
  return nullptr;
}

// The desktop window manager of one identity (BrowserContext): one foreground
// window, a window coming to the foreground is uncovered, and a minimized
// window forgets its page focus. Browser windows are picked up the first time
// they get native focus (every window does when it is first shown or
// activated); activation changes are then followed through WidgetObserver.
class ForegroundWindowTracker : public views::NativeViewFocusChangeListener,
                                public views::WidgetObserver {
 public:
  ForegroundWindowTracker() {
    views::NativeViewFocusManager::GetInstance()->AddFocusChangeListener(this);
  }

  // views::NativeViewFocusChangeListener:
  void OnNativeFocusChanged(gfx::NativeView focused_now) override {
    views::Widget* widget =
        focused_now ? views::Widget::GetWidgetForNativeView(focused_now)
                    : nullptr;
    widget = widget ? widget->GetTopLevelWidget() : nullptr;
    if (!widget || observed_.contains(widget) || !BrowserContextOf(widget)) {
      return;
    }
    observed_.insert(widget);
    widget->AddObserver(this);
    if (widget->IsActive()) {
      OnWidgetActivationChanged(widget, true);
    }
  }

  // views::WidgetObserver:
  void OnWidgetActivationChanged(views::Widget* widget, bool active) override {
    if (busy_) {
      return;
    }
    base::AutoReset<bool> guard(&busy_, true);
    if (!active) {
      // Once minimizing has settled (the focus manager stores the focused
      // view while deactivating), drop the stored page focus: Windows
      // restores a minimized Chrome window without refocusing the page.
      if (widget->IsMinimized()) {
        base::SequencedTaskRunner::GetCurrentDefault()->PostTask(
            FROM_HERE, base::BindOnce(
                           [](base::WeakPtr<views::Widget> w) {
                             if (w && w->IsMinimized() &&
                                 w->GetFocusManager()) {
                               w->GetFocusManager()->SetStoredFocusView(
                                   nullptr);
                             }
                           },
                           widget->GetWeakPtr()));
      }
      return;
    }
    // The foreground window is on top: no longer covered (focus first, then
    // visible, as Windows recomputes occlusion after activation).
    aura::WindowTreeHost* host = widget->GetNativeWindow()->GetHost();
    if (host && host->GetNativeWindowOcclusionState() ==
                    aura::Window::OcclusionState::OCCLUDED) {
      host->SetNativeWindowOcclusionState(
          aura::Window::OcclusionState::VISIBLE, SkRegion());
    }
    content::BrowserContext* context = BrowserContextOf(widget);
    if (!context) {
      return;
    }
    for (views::Widget* other : BrowserWidgetsOf(context)) {
      if (other != widget && other->IsActive()) {
        other->Deactivate();
      }
    }
  }

  void OnWidgetDestroying(views::Widget* widget) override {
    widget->RemoveObserver(this);
    observed_.erase(widget);
  }

 private:
  bool busy_ = false;
  std::set<views::Widget*> observed_;
};

class BrowserTabLifecycleDelegate : public TabLifecycleDelegate {
 public:
  std::string SetWindowState(void* web_contents, WindowState state) override {
    auto* contents = static_cast<content::WebContents*>(web_contents);
    aura::Window* top = contents->GetTopLevelNativeWindow();
    views::Widget* widget =
        top ? views::Widget::GetWidgetForNativeWindow(top) : nullptr;
    aura::WindowTreeHost* host = top ? top->GetHost() : nullptr;
    if (!widget || !host) {
      return "Kuromium.setWindowState: the target is not in a browser window";
    }
    switch (state) {
      case WindowState::kActive:
        // Like clicking the window or its taskbar button: restore, come to
        // the front (focus first), then the window is uncovered. Windows
        // Chrome restored from the taskbar is active but its page is not
        // focused again (document.hasFocus() stays false until a click).
        if (widget->IsMinimized()) {
          if (views::FocusManager* fm = widget->GetFocusManager()) {
            fm->SetStoredFocusView(nullptr);
          }
          widget->Restore();
        }
        widget->Activate();
        host->SetNativeWindowOcclusionState(
            aura::Window::OcclusionState::VISIBLE, SkRegion());
        break;
      case WindowState::kInactive:
        // Another application took the foreground; Chrome stays uncovered.
        host->SetNativeWindowOcclusionState(
            aura::Window::OcclusionState::VISIBLE, SkRegion());
        widget->Deactivate();
        break;
      case WindowState::kOccluded:
        // Another application's window covers Chrome: deactivation first,
        // then the occlusion tracker hides the tabs (Windows order).
        widget->Deactivate();
        host->SetNativeWindowOcclusionState(
            aura::Window::OcclusionState::OCCLUDED, SkRegion());
        break;
      case WindowState::kMinimized:
        host->SetNativeWindowOcclusionState(
            aura::Window::OcclusionState::VISIBLE, SkRegion());
        widget->Minimize();
        if (views::FocusManager* fm = widget->GetFocusManager()) {
          fm->SetStoredFocusView(nullptr);
        }
        break;
    }
    return std::string();
  }

  std::string SetFreezingVote(void* web_contents, bool vote) override {
    auto* contents = static_cast<content::WebContents*>(web_contents);
    if (!performance_manager::PerformanceManager::IsAvailable()) {
      return "Kuromium.setFreezingVote: performance manager unavailable";
    }
    if (vote) {
      auto* holder = FreezingVoteHolder::GetOrCreateForWebContents(contents);
      if (!holder->vote) {
        holder->vote.emplace(contents);
      }
    } else if (auto* holder = FreezingVoteHolder::FromWebContents(contents)) {
      holder->vote.reset();
    }
    return std::string();
  }

  void Describe(void* web_contents, base::DictValue* out) override {
    auto* contents = static_cast<content::WebContents*>(web_contents);
    out->Set("visibility", VisibilityName(contents->GetVisibility()));
    aura::Window* top = contents->GetTopLevelNativeWindow();
    if (views::Widget* widget =
            top ? views::Widget::GetWidgetForNativeWindow(top) : nullptr) {
      std::string state = "inactive";
      if (widget->IsMinimized()) {
        state = "minimized";
      } else if (top->GetHost() &&
                 top->GetHost()->GetNativeWindowOcclusionState() ==
                     aura::Window::OcclusionState::OCCLUDED) {
        state = "occluded";
      } else if (widget->IsActive()) {
        state = "active";
      }
      out->Set("windowState", state);
    }
    auto* holder = FreezingVoteHolder::FromWebContents(contents);
    out->Set("freezingVote", holder && holder->vote.has_value());
    base::WeakPtr<performance_manager::PageNode> page =
        performance_manager::PerformanceManager::IsAvailable()
            ? performance_manager::PerformanceManager::
                  GetPrimaryPageNodeForWebContents(contents)
            : nullptr;
    if (page) {
      out->Set("frozen",
               page->GetLifecycleState() ==
                   performance_manager::PageNode::LifecycleState::kFrozen);
      auto details =
          performance_manager::freezing::GetCanFreezeDetailsForPageNode(
              page.get());
      base::ListValue reasons;
      for (auto r : details.cannot_freeze_reasons) {
        // Only gates "infinite tabs" freezing, never the vote path.
        if (r == performance_manager::freezing::CannotFreezeReason::
                     kMostRecentlyUsed) {
          continue;
        }
        reasons.Append(
            performance_manager::freezing::CannotFreezeReasonToString(r));
      }
      out->Set("cannotFreezeReasons", std::move(reasons));
    }
  }

  void SetSystemDialog(int child_id, int frame_routing_id, bool shown) override {
    content::RenderFrameHost* rfh =
        content::RenderFrameHost::FromID(child_id, frame_routing_id);
    content::WebContents* contents =
        rfh ? content::WebContents::FromRenderFrameHost(rfh) : nullptr;
    aura::Window* top = contents ? contents->GetTopLevelNativeWindow() : nullptr;
    views::Widget* widget =
        top ? views::Widget::GetWidgetForNativeWindow(top) : nullptr;
    std::erase_if(taken_, [](const auto& w) { return !w; });
    if (!widget) {
      return;
    }
    if (shown) {
      // The dialog is a separate top-level window: Chrome's window stays
      // visible but is no longer the foreground one.
      if (widget->IsActive()) {
        taken_.push_back(widget->GetWeakPtr());
        widget->Deactivate();
      }
      return;
    }
    auto it = std::ranges::find_if(
        taken_, [&](const auto& w) { return w.get() == widget; });
    if (it == taken_.end()) {
      return;
    }
    taken_.erase(it);
    // Give the foreground back unless the caller moved it meanwhile (window
    // minimized, or another window of the identity activated).
    if (widget->IsMinimized() || widget->IsActive()) {
      return;
    }
    for (views::Widget* other : BrowserWidgetsOf(contents->GetBrowserContext())) {
      if (other != widget && other->IsActive()) {
        return;
      }
    }
    widget->Activate();
  }

 private:
  std::vector<base::WeakPtr<views::Widget>> taken_;
};

}  // namespace

void InstallBrowserTabLifecycleDelegate() {
  static base::NoDestructor<BrowserTabLifecycleDelegate> delegate;
  SetTabLifecycleDelegate(delegate.get());
  if (NativeTabLifecycleEnabled()) {
    static base::NoDestructor<ForegroundWindowTracker> tracker;
  }
}

}  // namespace kuromium
