import { useCallback, useRef } from "react";

import { useIsPhone } from "./useIsPhone";

/**
 * On a phone the decision bar is fixed to the bottom; the page is padded by its measured height
 * (--decide-h). The banner ref brings a 409 banner into view (CSS keeps it clear of the bar).
 */
export function usePinnedBar() {
  const phone = useIsPhone();
  const observer = useRef<ResizeObserver | null>(null);
  const barRef = useCallback((node: HTMLElement | null) => {
    observer.current?.disconnect();
    observer.current = null;
    const root = document.documentElement;
    if (!node || !phone || typeof ResizeObserver === "undefined") { root.style.removeProperty("--decide-h"); return; }
    const apply = () => root.style.setProperty("--decide-h", `${node.offsetHeight}px`);
    apply();
    observer.current = new ResizeObserver(apply);
    observer.current.observe(node);
  }, [phone]);
  const bannerRef = useCallback((node: HTMLElement | null) => { if (phone) node?.scrollIntoView?.({ block: "nearest" }); }, [phone]);
  return { phone, barRef, bannerRef };
}
