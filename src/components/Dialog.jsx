import React, { useEffect, useId, useRef } from "react";
import { Button, Icon } from "./Controls.jsx";

/** A window over the page. Escape, the close button and a press beside it close it. */
export default function Dialog({ title, onClose, children }) {
  const element = useRef(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = element.current;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  const close = () => element.current.close();
  return (
    <dialog
      ref={element}
      className="ui-dialog"
      aria-labelledby={titleId}
      onClose={onClose}
      onPointerDown={(event) => {
        if (event.target === element.current) close();
      }}
    >
      <div className="ui-dialog-content">
        <header className="ui-dialog-head">
          <h3 id={titleId}>{title}</h3>
          <Button className="ui-dialog-close" aria-label="닫기" onClick={close}>
            <Icon name="close" size={22} />
          </Button>
        </header>
        {children}
      </div>
    </dialog>
  );
}
