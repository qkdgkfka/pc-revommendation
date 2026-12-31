import React, { useRef } from "react";
import { partUrl } from "../domain/urls.js";
import { useBrowserLayoutEffect } from "./motion/motion.js";

const ICONS = {
  cpu: "M8 8h8v8H8z M5 9H2m3 6H2m20-6h-3m3 6h-3M9 5V2m6 3V2M9 22v-3m6 3v-3 M5 5h14v14H5z",
  mb: "M5 3h14v18H5z M8 6h5v5H8z M8 15h8m-8 3h8m0-12v5",
  gpu: "M3 6h18v12H3z M7 18v3m4-3v3 M8 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6 M17 9v6",
  ram: "M2 7h20v10H2z M5 10h3v4H5zm6 0h3v4h-3zm6 0h2v4h-2 M5 17v3m4-3v3m4-3v3m4-3v3",
  storage: "M6 4h12l3 16H3z M4 16h16",
  hdd: "M5 3h14v18H5z M12 7a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M12 11l4 4",
  psu: "M13 2L4 14h7l-1 8 10-13h-7z",
  case: "M6 2h12v20H6z M9 6h6m-6 4h6m-6 7h1",
  software: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  search: "M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14 M15 15l6 6",
  close: "M6 6l12 12M18 6L6 18",
  down: "M5 9l7 7 7-7",
  check: "M5 12l4 4L19 6",
  reset: "M3 10a9 9 0 1 1 1 8 M3 3v7h7",
  trend: "M3 17l6-6 4 4 8-9 M15 6h6v6",
  link: "M14 4h6v6 M20 4l-9 9 M18 14v6H4V6h6",
  wait: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18 M12 7v5l3 3",
  equal: "M5 9h14 M5 15h14",
  up: "M12 20V5 M6 11l6-6 6 6",
};

export function Icon({ name, size = 20 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d={ICONS[name] || ICONS.cpu} />
    </svg>
  );
}

export function Button({ className = "", ...props }) {
  return (
    <button type="button" className={`pc-button ${className}`} {...props} />
  );
}

/** A link to the page of a part at its shop, which opens beside the app. */
export function ShopLink({ part, ...props }) {
  return (
    <a
      href={partUrl(part)}
      target="_blank"
      rel="noopener noreferrer"
      {...props}
    />
  );
}

export function PageHeading({ title, children }) {
  return (
    <header className="ui-page-heading">
      <h2>{title}</h2>
      <p>{children}</p>
    </header>
  );
}

export function SegmentedControl({
  label,
  options,
  value,
  onChange,
  className = "",
}) {
  const group = useRef(null);
  const mark = useRef(null);
  const place = () => {
    const chosen = group.current.querySelector('[aria-pressed="true"]');
    mark.current.hidden = !chosen;
    if (!chosen) return;
    const { offsetLeft, offsetTop, offsetWidth, offsetHeight } = chosen;
    mark.current.style.translate = `${offsetLeft}px ${offsetTop}px`;
    mark.current.style.width = offsetWidth + "px";
    mark.current.style.height = offsetHeight + "px";
  };
  useBrowserLayoutEffect(place, [value, options.length]);
  // The mark slides to another option, but follows a change of size at once.
  useBrowserLayoutEffect(() => {
    let frame = 0;
    const observer = new ResizeObserver(() => {
      group.current.classList.remove("is-placed");
      place();
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() =>
        group.current?.classList.add("is-placed"),
      );
    });
    group.current
      .querySelectorAll("button")
      .forEach((button) => observer.observe(button));
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [options.length]);
  return (
    <div
      ref={group}
      className={`ui-segmented ${className}`}
      role="group"
      aria-label={label}
    >
      {options.map((option) => (
        <Button
          key={option.value}
          id={option.id}
          aria-pressed={value === option.value}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </Button>
      ))}
      <span ref={mark} className="motion-segment" aria-hidden="true" />
    </div>
  );
}
