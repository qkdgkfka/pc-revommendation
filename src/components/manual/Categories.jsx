import React from "react";
import { BUILDER_PARTS } from "../../domain/parts.js";
import { useStore } from "../../state/context.jsx";
import { Button, Icon } from "../Controls.jsx";

function Categories({ type, parts }) {
  const store = useStore();
  return (
    <nav className="pc-categories ui-panel" aria-label="부품 카테고리">
      {BUILDER_PARTS.map(({ key, label }) => (
        <Button
          key={key}
          aria-pressed={type === key}
          className={type === key ? "is-active" : ""}
          onClick={() => store.setPart(key)}
        >
          <Icon name={key} />
          <span>{label}</span>
          {parts[key] ? (
            <span className="pc-category-check">
              <Icon name="check" size={14} />
            </span>
          ) : null}
        </Button>
      ))}
    </nav>
  );
}

export default React.memo(Categories);
