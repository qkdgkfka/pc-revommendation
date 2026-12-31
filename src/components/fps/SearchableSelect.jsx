import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { productMatchesQuery } from "../../domain/productSearch.js";
import { Icon } from "../Controls.jsx";
import GameArtwork from "../GameArtwork.jsx";

/** What a search compares with an item of the list, as if it were a product of a shop. */
function searchedProduct(item) {
  return {
    name: [item.label || item.name, item.english_title, ...(item.aliases || [])]
      .filter(Boolean)
      .join(" "),
    brand: item.vendor,
    model: item.id.replaceAll("_", " "),
  };
}

function optionForKey(key, index, last) {
  if (key === "Home") return 0;
  if (key === "End") return last;
  return Math.max(0, Math.min(last, index + (key === "ArrowDown" ? 1 : -1)));
}

/** A menu whose items the visitor finds by typing a part of their name. */
export default function SearchableSelect({
  label,
  placeholder,
  items,
  value,
  onChange,
  icon,
  gameImages = false,
}) {
  const id = useId();
  const list = useRef(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const selected = items.find((item) => item.id === value);
  const matches = useMemo(
    () =>
      query.trim()
        ? items.filter((item) =>
            productMatchesQuery(query, searchedProduct(item)),
          )
        : items,
    [items, query],
  );
  const last = Math.max(0, matches.length - 1);
  const highlighted = Math.min(active, last);
  useEffect(() => {
    if (open)
      list.current?.children[highlighted]?.scrollIntoView({ block: "nearest" });
  }, [open, highlighted]);
  function show() {
    setQuery("");
    setActive(0);
    setOpen(true);
  }
  function close() {
    setOpen(false);
    setQuery("");
  }
  function choose(item) {
    onChange(item.id);
    close();
  }
  function handleKey(event) {
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      if (open) setActive(optionForKey(event.key, highlighted, last));
      else show();
    } else if (event.key === "Enter" && open) {
      event.preventDefault();
      if (matches[highlighted]) choose(matches[highlighted]);
    } else if (event.key === "Escape" && open) {
      event.preventDefault();
      close();
    }
  }
  return (
    <div
      className="fps-select"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) close();
      }}
    >
      <label htmlFor={id}>
        <Icon name={icon || "search"} size={17} />
        {label}
      </label>
      <div className={`fps-select-control${gameImages ? " with-artwork" : ""}`}>
        {gameImages && selected ? <GameArtwork id={selected.id} /> : null}
        <input
          id={id}
          role="combobox"
          aria-expanded={open}
          aria-controls={`${id}-list`}
          aria-autocomplete="list"
          aria-activedescendant={
            open && matches.length ? `${id}-option-${highlighted}` : undefined
          }
          autoComplete="off"
          placeholder={placeholder}
          value={open ? query : selected?.label || selected?.name || ""}
          onFocus={show}
          onClick={() => {
            if (!open) show();
          }}
          onChange={(event) => {
            setQuery(event.target.value);
            setActive(0);
            setOpen(true);
          }}
          onKeyDown={handleKey}
        />
        <Icon name="down" size={16} />
      </div>
      {open ? (
        <div className="fps-select-popup">
          <div
            ref={list}
            id={`${id}-list`}
            role="listbox"
            aria-label={`${label} 목록`}
          >
            {matches.map((item, index) => (
              <button
                key={item.id}
                id={`${id}-option-${index}`}
                type="button"
                role="option"
                tabIndex={-1}
                aria-selected={item.id === value}
                className={index === highlighted ? "is-active" : ""}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => choose(item)}
              >
                {gameImages ? <GameArtwork id={item.id} lazy /> : null}
                <span>{item.label || item.name}</span>
                {item.id === value ? <Icon name="check" size={16} /> : null}
              </button>
            ))}
          </div>
          {!matches.length ? (
            <p role="status">일치하는 항목이 없습니다.</p>
          ) : (
            <span className="fps-select-count">
              {matches.length}개 · 방향키와 Enter로 선택
            </span>
          )}
        </div>
      ) : null}
    </div>
  );
}
