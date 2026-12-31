import React, { useEffect, useId, useRef, useState } from "react";
import { GAME_CATEGORIES } from "../domain/options.js";
import { useApp } from "../state/context.jsx";
import { gameCategoryFor } from "../state/initialState.js";
import GameArtwork from "./GameArtwork.jsx";
import "./game-picker.css";

/** The most and the least height of the list, and the space it keeps from the edge of the window. */
const LIST_HEIGHT = 280;
const LEAST_LIST_HEIGHT = 100;
const MARGIN = 12;
const GAP = "calc(100% + 5px)";

/** Open the list below its button, or above it where only that side has room for it. */
function placeList({ top: above, bottom }) {
  const below = window.innerHeight - bottom;
  const upward = below < LIST_HEIGHT && above > below;
  const room = (upward ? above : below) - MARGIN;
  return {
    top: upward ? "auto" : GAP,
    bottom: upward ? GAP : "auto",
    maxHeight: Math.max(LEAST_LIST_HEIGHT, Math.min(LIST_HEIGHT, room)),
  };
}

function optionForKey(key, index, count) {
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return (index + (key === "ArrowDown" ? 1 : -1) + count) % count;
}

/** The category and the game, for the recommendation or, with `manual`, for the build of the visitor. */
export default function GamePicker({ manual = false }) {
  const { state, store } = useApp([
    "games",
    "csGameCategory",
    "gameCategory",
    "csGame",
    "game",
  ]);
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState({});
  const wrapper = useRef(null);
  const trigger = useRef(null);
  const list = useRef(null);
  const id = useId();
  const category = manual ? state.csGameCategory : state.gameCategory;
  const value = manual ? state.csGame : state.game;
  const games = open
    ? state.games.filter(
        (game) => gameCategoryFor(game.id, state.games) === category,
      )
    : [];
  const selected = state.games.find((game) => game.id === value);
  useEffect(() => {
    if (!open) return;
    const close = (event) => {
      if (!wrapper.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [open]);
  useEffect(() => {
    if (open)
      (
        list.current?.querySelector('[aria-selected="true"]') ||
        list.current?.firstElementChild
      )?.focus();
  }, [open]);
  function show() {
    setPosition(placeList(trigger.current.getBoundingClientRect()));
    setOpen(true);
  }
  function handleListKey(event) {
    const { key } = event;
    const options = [...list.current.children];
    const index = options.indexOf(document.activeElement);
    if (key === "Escape") {
      event.preventDefault();
      setOpen(false);
      trigger.current.focus();
    } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(key)) {
      event.preventDefault();
      options[optionForKey(key, index, options.length)]?.focus();
    } else if (key.length === 1 && key !== " ") {
      const matches = (option) =>
        option.textContent.toLowerCase().startsWith(key.toLowerCase());
      const match =
        options.slice(index + 1).find(matches) || options.find(matches);
      match?.focus();
    }
  }
  return (
    <div className="game-select-stack">
      <select
        id={manual ? "csGameCategorySelect" : "gameCategorySelect"}
        className={manual ? "custom-game-select" : "gsel"}
        aria-label="게임 카테고리"
        value={category}
        onChange={(event) =>
          store.chooseGameCategory(event.target.value, manual)
        }
      >
        {GAME_CATEGORIES.map(({ id: key, label }) => (
          <option key={key} value={key}>
            {label}
          </option>
        ))}
      </select>
      <div
        className="game-picker"
        ref={wrapper}
        onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget))
            setOpen(false);
        }}
      >
        <button
          ref={trigger}
          type="button"
          id={manual ? "csGameSelect" : "gameSelect"}
          className="game-picker-trigger"
          aria-label="세부 게임"
          aria-haspopup="listbox"
          aria-controls={id}
          aria-expanded={open}
          onClick={() => (open ? setOpen(false) : show())}
          onKeyDown={(event) => {
            if (["ArrowDown", "ArrowUp"].includes(event.key)) {
              event.preventDefault();
              show();
            }
          }}
        >
          {selected ? (
            <>
              <GameArtwork id={selected.id} />
              {selected.label}
            </>
          ) : (
            "게임 선택"
          )}
        </button>
        <div
          id={id}
          className="game-picker-options"
          ref={list}
          role="listbox"
          aria-label="게임 목록"
          hidden={!open}
          style={position}
          onKeyDown={handleListKey}
        >
          {games.map((game) => (
            <button
              type="button"
              key={game.id}
              tabIndex={-1}
              role="option"
              aria-selected={game.id === value}
              data-value={game.id}
              onClick={() => {
                store.update(manual ? { csGame: game.id } : { game: game.id });
                setOpen(false);
                trigger.current.focus();
              }}
            >
              <GameArtwork id={game.id} lazy />
              {game.label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
