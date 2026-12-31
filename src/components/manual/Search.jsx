import React from "react";
import { BUILDER_META } from "../../domain/parts.js";
import { useApp } from "../../state/context.jsx";
import { Icon } from "../Controls.jsx";

function Search({ type }) {
  const { state, store } = useApp(["productDraft", "browse"]);
  const search = (event) => {
    event.preventDefault();
    const retry = Boolean(store.domain().browseStateFor(type).error);
    store.update({ productQuery: state.productDraft.trim() });
    void store.loadProducts(type, { force: retry });
  };
  return (
    <div className="pc-browser-head">
      <div>
        <h3 id="builderCategoryTitle">{BUILDER_META[type].label}</h3>
        <p>필요한 사양으로 좁혀보세요</p>
      </div>
      <form className="pc-search" role="search" onSubmit={search}>
        <Icon name="search" size={19} />
        <input
          id="productSearchInput"
          type="search"
          value={state.productDraft}
          onChange={(event) =>
            store.update({ productDraft: event.target.value })
          }
          placeholder="제품명, 칩셋, 소켓 검색"
          aria-label="부품 검색"
        />
        <button
          type="submit"
          id="refreshProductsBtn"
          className="pc-button pc-primary"
        >
          검색
        </button>
      </form>
    </div>
  );
}

export default React.memo(Search);
