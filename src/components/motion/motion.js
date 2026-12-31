import { useEffect, useLayoutEffect, useRef } from "react";

// Rendering to a string, as the tests do, has no layout to wait for.
export const useBrowserLayoutEffect =
  typeof window === "undefined" ? useEffect : useLayoutEffect;

export const canAnimate = () =>
  typeof window !== "undefined" &&
  typeof Element.prototype.animate === "function" &&
  document.visibilityState === "visible" &&
  !window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const PRESSABLE = "button:not(:disabled), summary";
const PRESS_DEPTH = 7; // Pixels, so that wide and small buttons give way alike.
const DEEPEST_SCALE = 0.93;
const EASE_OUT = "cubic-bezier(0.22, 1, 0.36, 1)";
const SPRING_BACK = "cubic-bezier(0.34, 1.7, 0.6, 1)";

/** Every button gives way under the finger and springs back. Returns a function that stops it. */
export function startPressEffect(root = document) {
  let pressed = null;
  const press = (event) => {
    const element = event.target.closest?.(PRESSABLE);
    if (!element || event.button > 0 || !canAnimate()) return;
    release();
    const width = element.offsetWidth || 1;
    const scale = Math.max(DEEPEST_SCALE, 1 - PRESS_DEPTH / width);
    const animation = element.animate([{ scale: 1 }, { scale }], {
      duration: 100,
      easing: "ease-out",
      fill: "forwards",
    });
    pressed = { element, animation, scale };
  };
  const release = () => {
    if (!pressed) return;
    const { element, animation, scale } = pressed;
    pressed = null;
    animation.cancel();
    element.animate([{ scale }, { scale: 1 }], {
      duration: 320,
      easing: SPRING_BACK,
    });
  };
  const ends = ["pointerup", "pointercancel", "dragend"];
  root.addEventListener("pointerdown", press);
  ends.forEach((name) => root.addEventListener(name, release));
  return () => {
    root.removeEventListener("pointerdown", press);
    ends.forEach((name) => root.removeEventListener(name, release));
  };
}

/** The children of the element rise into place one after another when they are scrolled to. */
export function useReveal() {
  const container = useRef(null);
  useEffect(() => {
    if (!canAnimate() || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver((entries) => {
      entries
        .filter((entry) => entry.isIntersecting)
        .forEach(({ target }, order) => {
          observer.unobserve(target);
          target.animate(
            [
              { opacity: 0, translate: "0 16px" },
              { opacity: 1, translate: "0 0" },
            ],
            {
              duration: 450,
              delay: order * 50,
              easing: EASE_OUT,
              fill: "backwards",
            },
          );
        });
    });
    [...container.current.children].forEach((child) => observer.observe(child));
    return () => observer.disconnect();
  }, []);
  return container;
}
