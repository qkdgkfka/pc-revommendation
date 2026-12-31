import React, { useMemo } from "react";
import { useApp, useStore } from "../../state/context.jsx";
import { Icon, Button } from "../Controls.jsx";
import {
  money,
  effectivePrice,
  priceProvenance,
  fullProductName,
  marketName,
  partUrl,
} from "../../domain/products.js";
import { ProductImage } from "../ProductImage.jsx";
import { productSpecs } from "./productSpecs.js";

const h = React.createElement;
function ProductRow({ part, type, selected, onOpen }) {
  const store = useStore();
  const price = effectivePrice(part);
  const provenance = priceProvenance(part);
  const shop = partUrl(part);
  return h(
    "article",
    {
      className: "pc-product-row" + (selected ? " is-selected" : ""),
      "data-part-id": part.id,
      // The whole row opens the details; the name is the button for it.
      onClick: (event) => {
        if (!event.target.closest("a, .pc-product-action button"))
          onOpen({ part, type });
      },
    },
    h(ProductImage, { part, type }),
    h(
      "div",
      { className: "pc-product-info" },
      h(
        "button",
        {
          type: "button",
          className: "pc-product-name",
          "aria-haspopup": "dialog",
        },
        fullProductName(part),
      ),
      h(
        "div",
        { className: "pc-specs" },
        productSpecs(part, type).map((b, i) => h("span", { key: i }, b)),
      ),
      provenance.text &&
        h("p", { className: "pc-price-source" }, provenance.text),
      h(
        "p",
        { className: "pc-product-links" },
        h(
          "span",
          { "aria-hidden": true },
          h(Icon, { name: "trend", size: 15 }),
          "상세 · 가격 추이",
        ),
        h(
          "a",
          { href: shop, target: "_blank", rel: "noopener noreferrer" },
          marketName(shop),
          h(Icon, { name: "link", size: 14 }),
        ),
      ),
    ),
    h(
      "div",
      { className: "pc-product-action" },
      h("strong", null, price == null ? "가격 미확인" : money(price)),
      h(
        Button,
        {
          className: selected ? "pc-added" : "pc-add",
          "aria-pressed": selected,
          onClick: () =>
            selected
              ? store.clearProduct(type)
              : store.selectProduct(type, part.id),
        },
        h(Icon, { name: selected ? "check" : "close", size: 14 }),
        selected ? "선택됨" : "담기",
      ),
    ),
  );
}
const MemoProductRow = React.memo(ProductRow);
const LoadingRow = (_, index) =>
  h(
    "div",
    {
      key: index,
      className: "motion-skeleton",
      "aria-hidden": true,
    },
    h("span"),
    h("div", null, h("span"), h("span")),
    h("span"),
  );
function Results({ type, parts, onOpen }) {
  const { state, store } = useApp([
    "browse",
    "builderFilters",
    "productQuery",
    "productSource",
    "productSort",
    "productFacets",
  ]);
  const { browseStateFor, builderSearchKey } = store.domain();
  const browse = browseStateFor(type);
  const current = browse.requestKey === builderSearchKey(type) && browse.loaded;
  const products = useMemo(
    () => store.domain().filteredProducts(type),
    [
      store,
      type,
      state.browse,
      state.builderFilters,
      state.productQuery,
      state.productSource,
      state.productSort,
      state.productFacets,
    ],
  );
  return h(
    React.Fragment,
    null,
    h(
      "div",
      { className: "pc-results-toolbar" },
      h("strong", { id: "productCount" }, `${products.length}개 표시`),
      h(
        "div",
        { className: "pc-results-controls" },
        h(
          "select",
          {
            id: "productSourceSelect",
            value: state.productSource,
            "aria-label": "가격 검색처",
            onChange: (e) => {
              store.update({ productSource: e.target.value });
              void store.loadProducts();
            },
          },
          ["all", "danawa", "compuzone"].map((v, i) =>
            h(
              "option",
              { key: v, value: v },
              ["다나와 + 컴퓨존", "다나와", "컴퓨존"][i],
            ),
          ),
        ),
        h(
          "select",
          {
            id: "productSortSelect",
            value: state.productSort,
            "aria-label": "제품 정렬",
            onChange: (e) => {
              store.update({ productSort: e.target.value });
              void store.loadProducts();
            },
          },
          [
            ["popular", "검색처 기본순"],
            ["price_asc", "낮은 가격순"],
            ["price_desc", "높은 가격순"],
            ["name", "상품명순"],
          ].map(([value, label]) => h("option", { key: value, value }, label)),
        ),
      ),
    ),
    h(
      "p",
      { className: "pc-result-note", role: "status", id: "productBrowseNote" },
      browse.loading
        ? "조건에 맞는 제품과 가격을 검색하고 있어요."
        : browse.error
          ? browse.error
          : browse.partial
            ? "일부 결과를 먼저 표시합니다. 더 보기로 검색을 이어갈 수 있어요."
            : "판매처 사양 기준 · 가격과 이름 정렬은 불러온 제품에 적용됩니다.",
    ),
    h(
      "div",
      {
        id: "productList",
        className: "pc-product-list",
        "aria-busy": browse.loading,
      },
      products.map((part) =>
        h(MemoProductRow, {
          key: part.id,
          part,
          type,
          selected: parts[type]?.id === part.id,
          onOpen,
        }),
      ),
      !products.length && browse.loading
        ? Array.from({ length: 5 }, LoadingRow)
        : null,
      !products.length && !browse.loading
        ? h(
            "div",
            { className: "pc-empty" },
            h(Icon, { name: "search", size: 32 }),
            h(
              "h4",
              null,
              browse.error
                ? browse.errorKind === "timeout"
                  ? "판매처 응답 시간이 초과됐어요"
                  : browse.errorKind === "cancelled"
                    ? "검색을 취소했어요"
                    : "판매처에 연결하지 못했어요"
                : "조건에 맞는 제품이 없어요",
            ),
            h(
              "p",
              null,
              browse.error ||
                "검색어를 바꾸거나 선택 조건을 줄여보세요. 사양이 없는 제품은 조건 검색에서 제외됩니다.",
            ),
            h(
              Button,
              {
                onClick: browse.error
                  ? () => store.retryProducts(type)
                  : store.resetFilters,
              },
              browse.error ? "판매처 다시 확인" : "선택 조건 초기화",
            ),
          )
        : null,
    ),
    current && browse.hasMore
      ? h(
          Button,
          {
            id: "loadMoreProductsBtn",
            className: "pc-load-more",
            disabled: browse.loading,
            onClick: () => void store.loadProducts(type, { append: true }),
          },
          browse.loading ? "불러오는 중…" : "제품 더 보기",
          h(Icon, { name: "down", size: 16 }),
        )
      : null,
  );
}

export default React.memo(Results);
