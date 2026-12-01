// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_TAB_LIFECYCLE_BROWSER_H_
#define COMPONENTS_KUROMIUM_TAB_LIFECYCLE_BROWSER_H_

namespace kuromium {

// Registers the views/aura/performance-manager implementation of
// TabLifecycleDelegate. Called once from the browser UI startup.
void InstallBrowserTabLifecycleDelegate();

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_TAB_LIFECYCLE_BROWSER_H_
