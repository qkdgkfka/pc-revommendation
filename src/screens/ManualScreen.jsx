import React, { useEffect, useState } from "react";
import { Compatibility } from "../components/Compatibility.jsx";
import { Button, PageHeading } from "../components/Controls.jsx";
import Cart from "../components/manual/Cart.jsx";
import Categories from "../components/manual/Categories.jsx";
import Filters from "../components/manual/Filters.jsx";
import PartDetail from "../components/manual/PartDetail.jsx";
import Products from "../components/manual/Products.jsx";
import Search from "../components/manual/Search.jsx";
import AddedToast from "../components/motion/AddedToast.jsx";
import Performance from "../components/Performance.jsx";
import { buildPrice, money } from "../domain/prices.js";
import { useApp } from "../state/context.jsx";
import "./manual-builder.css";

const showCart = () =>
  document
    .querySelector(".pc-cart")
    .scrollIntoView({ behavior: "smooth", block: "start" });

export default function ManualScreen() {
  const { state, store } = useApp(["builderPart", "selected", "partsCheck"]);
  const [opened, setOpened] = useState(null);
  const type = state.builderPart;
  const parts = state.selected;
  useEffect(() => {
    const { browse, builderPart } = store.getState();
    const { loaded, loading } = browse[builderPart] || {};
    if (!loaded && !loading) void store.loadProducts(builderPart);
  }, [store]);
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
  return (
    <>
      <PageHeading title="나만의 PC, 직접 골라보세요">
        원하는 부품을 선택하고, 가격과 예상 성능을 함께 확인하세요.
      </PageHeading>
      <div className="pc-workspace">
        <Categories type={type} parts={parts} />
        <section className="pc-main">
          <div className="pc-mobile-warning">
            <Compatibility
              parts={parts}
              check={state.partsCheck.data}
              id="manualCompatibilityInline"
            />
          </div>
          <section className="pc-browser ui-panel">
            <Search key={`search-${type}`} type={type} />
            <Filters key={`filters-${type}`} type={type} />
            <Products type={type} parts={parts} onOpen={setOpened} />
          </section>
        </section>
        <aside
          className="pc-estimate"
          tabIndex={0}
          aria-label="내 견적과 예상 성능"
        >
          <Cart parts={parts} onOpen={setOpened} />
          <Performance />
        </aside>
        <Button className="pc-mobile-cart-bar" onClick={showCart}>
          내 견적 · {selected.length}개 선택
          <strong>{money(buildPrice(selected).total)}</strong>
        </Button>
      </div>
      <AddedToast parts={parts} />
      {opened ? (
        <PartDetail
          {...opened}
          selected={parts[opened.type]?.id === opened.part.id}
          onClose={() => setOpened(null)}
        />
      ) : null}
    </>
  );
}
