import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { BUILDER_PARTS } from "../../domain/products.js";
import { Icon } from "../Controls.jsx";

const SHOWN_FOR = 1900;
const LEAVING_FOR = 200;

/** Confirms at the bottom of the screen that a part went into the build. */
export default function AddedToast({ parts }) {
  const previous = useRef(parts);
  const [toast, setToast] = useState(null);
  useEffect(() => {
    const before = previous.current;
    previous.current = parts;
    const added = BUILDER_PARTS.find(
      ({ key }) => parts[key] && parts[key].id !== before[key]?.id,
    );
    if (added)
      setToast((last) => ({ label: added.label, id: (last?.id || 0) + 1 }));
  }, [parts]);
  useEffect(() => {
    if (!toast) return;
    const leave = setTimeout(
      () => setToast((last) => last && { ...last, leaving: true }),
      SHOWN_FOR,
    );
    const remove = setTimeout(() => setToast(null), SHOWN_FOR + LEAVING_FOR);
    return () => {
      clearTimeout(leave);
      clearTimeout(remove);
    };
  }, [toast?.id]);
  return createPortal(
    <div className="motion-toast-area" role="status">
      {toast ? (
        <div
          key={toast.id}
          className={"motion-toast" + (toast.leaving ? " is-leaving" : "")}
        >
          <Icon name="check" size={18} />
          <span>
            <b>{toast.label}</b> 내 견적에 담았어요
          </span>
        </div>
      ) : null}
    </div>,
    document.body,
  );
}
