import React, { useEffect, useState } from "react";
import { useApp } from "../state/context.jsx";
import { money, effectivePrice } from "../domain/products.js";
import { Button, PageHeading } from "../components/Controls.jsx";
import { Compatibility } from "../components/Compatibility.jsx";
import Categories from "../components/manual/Categories.jsx";
import Filters from "../components/manual/Filters.jsx";
import Search from "../components/manual/Search.jsx";
import Results from "../components/manual/Products.jsx";
import Cart from "../components/manual/Cart.jsx";
import PartDetail from "../components/manual/PartDetail.jsx";
import AddedToast from "../components/motion/AddedToast.jsx";
import Performance from "../components/Performance.jsx";
import "../../manual_builder.css";
const h = React.createElement;
export default function ManualScreen() {
  const { state, store } = useApp(["builderPart", "selected", "partsCheck"]);
  const [opened, setOpened] = useState(null);
  useEffect(() => {
    const type = store.getState().builderPart;
    const browse = store.getState().browse[type];
    if (!browse?.loaded && !browse?.loading) void store.loadProducts(type);
  }, [store]);
  const type = state.builderPart;
  const parts = state.selected;
  useEffect(() => {
    void store.checkParts();
  }, [
    store,
    parts.cpu?.id,
    parts.mb?.id,
    parts.ram?.id,
    parts.gpu?.id,
    parts.psu?.id,
  ]);
  const selected = Object.values(parts).filter(Boolean);
  const total = selected.reduce((sum, p) => sum + (effectivePrice(p) || 0), 0);
  return h(
    React.Fragment,
    null,
    h(
      PageHeading,
      { title: "나만의 PC, 직접 골라보세요" },
      "원하는 부품을 선택하고, 가격과 예상 성능을 함께 확인하세요.",
    ),
    h(
      "div",
      { className: "pc-workspace" },
      h(Categories, { type, parts }),
      h(
        "section",
        { className: "pc-main" },
        h(
          "div",
          { className: "pc-mobile-warning" },
          h(Compatibility, { parts, check: state.partsCheck, inline: true }),
        ),
        h(
          "section",
          { className: "pc-browser ui-panel" },
          h(Search, { key: "search-" + type, type }),
          h(Filters, { key: "filters-" + type, type }),
          h(Results, { type, parts, onOpen: setOpened }),
        ),
      ),
      h(
        "aside",
        {
          className: "pc-estimate",
          tabIndex: 0,
          "aria-label": "내 견적과 예상 성능",
        },
        h(Cart, { parts, onOpen: setOpened }),
        h(Performance),
      ),
      h(
        Button,
        {
          className: "pc-mobile-cart-bar",
          onClick: () =>
            document
              .querySelector(".pc-cart")
              .scrollIntoView({ behavior: "smooth", block: "start" }),
        },
        `내 견적 · ${selected.length}개 선택`,
        h("strong", null, money(total)),
      ),
    ),
    h(AddedToast, { parts }),
    opened
      ? h(PartDetail, {
          ...opened,
          selected: parts[opened.type]?.id === opened.part.id,
          onClose: () => setOpened(null),
        })
      : null,
  );
}
