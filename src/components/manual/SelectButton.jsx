import React from "react";
import { useStore } from "../../state/context.jsx";
import { Button, Icon } from "../Controls.jsx";

/** Puts a part into the build, or takes it out again. */
export default function SelectButton({ part, type, selected }) {
  const store = useStore();
  return (
    <Button
      className={selected ? "pc-added" : "pc-add"}
      aria-pressed={selected}
      onClick={() =>
        selected ? store.clearProduct(type) : store.selectProduct(type, part.id)
      }
    >
      <Icon name={selected ? "check" : "close"} size={14} />
      {selected ? "선택됨" : "담기"}
    </Button>
  );
}
