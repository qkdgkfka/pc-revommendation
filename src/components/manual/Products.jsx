import React, { useMemo } from "react";
import { fullProductName } from "../../domain/names.js";
import { effectivePrice, money, priceProvenance } from "../../domain/prices.js";
import { productSpecs } from "../../domain/productSpecs.js";
import { marketName, partUrl } from "../../domain/urls.js";
import { useApp, useStore } from "../../state/context.jsx";
import { Button, Icon, ShopLink } from "../Controls.jsx";
import { ProductImage } from "../ProductImage.jsx";
import SelectButton from "./SelectButton.jsx";

const LOADING_ROWS = 5;
const SOURCES = [
  ["all", "다나와 + 컴퓨존"],
  ["danawa", "다나와"],
  ["compuzone", "컴퓨존"],
];
const SORTS = [
  ["popular", "검색처 기본순"],
  ["price_asc", "낮은 가격순"],
  ["price_desc", "높은 가격순"],
  ["name", "상품명순"],
];
const PROBLEMS = {
  timeout: "판매처 응답 시간이 초과됐어요",
  cancelled: "검색을 취소했어요",
};

const ProductRow = React.memo(({ part, type, selected, onOpen }) => {
  const price = effectivePrice(part);
  const provenance = priceProvenance(part);
  // The whole row opens the details; the name is the button for it.
  const open = (event) => {
    if (!event.target.closest("a, .pc-product-action button"))
      onOpen({ part, type });
  };
  return (
    <article
      className={`pc-product-row${selected ? " is-selected" : ""}`}
      data-part-id={part.id}
      onClick={open}
    >
      <ProductImage part={part} type={type} />
      <div className="pc-product-info">
        <button
          type="button"
          className="pc-product-name"
          aria-haspopup="dialog"
        >
          {fullProductName(part)}
        </button>
        <div className="pc-specs">
          {productSpecs(part, type).map((spec, index) => (
            <span key={index}>{spec}</span>
          ))}
        </div>
        {provenance.text && (
          <p className="pc-price-source">{provenance.text}</p>
        )}
        <p className="pc-product-links">
          <span aria-hidden>
            <Icon name="trend" size={15} />
            상세 · 가격 추이
          </span>
          <ShopLink part={part}>
            {marketName(partUrl(part))}
            <Icon name="link" size={14} />
          </ShopLink>
        </p>
      </div>
      <div className="pc-product-action">
        <strong>{price == null ? "가격 미확인" : money(price)}</strong>
        <SelectButton part={part} type={type} selected={selected} />
      </div>
    </article>
  );
});

const LoadingRow = () => (
  <div className="motion-skeleton" aria-hidden>
    <span />
    <div>
      <span />
      <span />
    </div>
    <span />
  </div>
);

/** One of the choices above the list, each of which starts a new search. */
function ListChoice({ id, field, label, options }) {
  const { state, store } = useApp([field]);
  return (
    <select
      id={id}
      value={state[field]}
      aria-label={label}
      onChange={(event) => {
        store.update({ [field]: event.target.value });
        void store.loadProducts();
      }}
    >
      {options.map(([value, text]) => (
        <option key={value} value={value}>
          {text}
        </option>
      ))}
    </select>
  );
}

function NoProducts({ type, browse }) {
  const store = useStore();
  return (
    <div className="pc-empty">
      <Icon name="search" size={32} />
      <h4>
        {browse.error
          ? PROBLEMS[browse.errorKind] || "판매처에 연결하지 못했어요"
          : "조건에 맞는 제품이 없어요"}
      </h4>
      <p>
        {browse.error ||
          "검색어를 바꾸거나 선택 조건을 줄여보세요. 사양이 없는 제품은 조건 검색에서 제외됩니다."}
      </p>
      <Button
        onClick={
          browse.error ? () => store.retryProducts(type) : store.resetFilters
        }
      >
        {browse.error ? "판매처 다시 확인" : "선택 조건 초기화"}
      </Button>
    </div>
  );
}

function searchNote({ loading, error, partial }) {
  if (loading) return "조건에 맞는 제품과 가격을 검색하고 있어요.";
  if (error) return error;
  return partial
    ? "일부 결과를 먼저 표시합니다. 더 보기로 검색을 이어갈 수 있어요."
    : "판매처 사양 기준 · 가격과 이름 정렬은 불러온 제품에 적용됩니다.";
}

function Products({ type, parts, onOpen }) {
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
  const current = browse.loaded && browse.requestKey === builderSearchKey(type);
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
  return (
    <>
      <div className="pc-results-toolbar">
        <strong id="productCount">{products.length}개 표시</strong>
        <div className="pc-results-controls">
          <ListChoice
            id="productSourceSelect"
            field="productSource"
            label="가격 검색처"
            options={SOURCES}
          />
          <ListChoice
            id="productSortSelect"
            field="productSort"
            label="제품 정렬"
            options={SORTS}
          />
        </div>
      </div>
      <p className="pc-result-note" role="status" id="productBrowseNote">
        {searchNote(browse)}
      </p>
      <div
        id="productList"
        className="pc-product-list"
        aria-busy={browse.loading}
      >
        {products.map((part) => (
          <ProductRow
            key={part.id}
            part={part}
            type={type}
            selected={parts[type]?.id === part.id}
            onOpen={onOpen}
          />
        ))}
        {!products.length && browse.loading
          ? Array.from({ length: LOADING_ROWS }, (_, index) => (
              <LoadingRow key={index} />
            ))
          : null}
        {!products.length && !browse.loading ? (
          <NoProducts type={type} browse={browse} />
        ) : null}
      </div>
      {current && browse.hasMore ? (
        <Button
          id="loadMoreProductsBtn"
          className="pc-load-more"
          disabled={browse.loading}
          onClick={() => void store.loadProducts(type, { append: true })}
        >
          {browse.loading ? "불러오는 중…" : "제품 더 보기"}
          <Icon name="down" size={16} />
        </Button>
      ) : null}
    </>
  );
}

export default React.memo(Products);
