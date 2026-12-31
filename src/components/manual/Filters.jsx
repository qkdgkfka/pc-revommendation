import React, { useState } from "react";
import { gpuSeriesGroups } from "../../domain/gpuModels.js";
import { useApp, useStore } from "../../state/context.jsx";
import { Button, Icon } from "../Controls.jsx";

const PRIMARY_FILTERS = {
  mb: ["manufacturer", "socket", "chipset", "memory_type", "form_factor"],
  ram: ["manufacturer", "memory_type", "capacity_gb", "speed", "cl"],
  hdd: ["manufacturer", "usage", "form_factor", "capacity_gb", "rpm"],
};
const PRIMARY_COUNT = 5;
const MODERN_SERIES = /RTX (50|40|30)|RX (9000|7000|6000)/;

function FilterRow({ label, children, ...props }) {
  return (
    <div className="pc-filter-row" {...props}>
      <div className="pc-filter-label">{label}</div>
      <div className="pc-filter-options">{children}</div>
    </div>
  );
}

function FilterChip({ selected, ...props }) {
  return (
    <Button
      className={selected ? "pc-chip is-active" : "pc-chip"}
      aria-pressed={selected}
      {...props}
    />
  );
}

function FilterGroup({ group, type }) {
  const { store } = useApp(["builderFilters"]);
  const [expanded, setExpanded] = useState(false);
  const limit = group.key === "socket" ? 4 : 6;
  const selected = store.domain().filterValues(type, group.key);
  const visible = expanded
    ? group.options
    : group.options.filter(
        ([value], index) => index < limit || selected.includes(value),
      );
  return (
    <FilterRow label={group.label} role="group" aria-label={group.label}>
      {visible.map(([value, label]) => (
        <FilterChip
          key={value}
          selected={selected.includes(String(value))}
          onClick={() => store.toggleFilter(type, group.key, value)}
        >
          {type === "cpu" && group.key === "platform"
            ? label.replace(" CPU용", "")
            : label}
        </FilterChip>
      ))}
      {group.options.length > limit ? (
        <Button
          className="pc-options-more"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? "접기" : "옵션 더보기"}
          <Icon name="down" size={14} />
        </Button>
      ) : null}
    </FilterRow>
  );
}

/** Graphics cards are chosen by generation first and then by model. */
function GraphicsSeries() {
  const { store } = useApp(["builderFilters", "browse", "catalogs", "pinned"]);
  const [showOlder, setShowOlder] = useState(false);
  const { filterValues, allKnownProductsFor } = store.domain();
  const vendors = filterValues("gpu", "vendor");
  const models = filterValues("gpu", "model");
  const [series] = filterValues("gpu", "series");
  const groups = gpuSeriesGroups(allKnownProductsFor("gpu")).filter(
    ({ vendor }) => !vendors.length || vendors.includes(vendor.toLowerCase()),
  );
  const modern = groups.filter(({ label }) => MODERN_SERIES.test(label));
  const active = groups.find(({ label }) => label === `${series} Series`);
  return (
    <div className="pc-gpu-hierarchy">
      <FilterRow label="GPU 시리즈">
        {(showOlder ? groups : modern).map((group) => (
          <FilterChip
            key={group.label}
            selected={group === active}
            onClick={() => store.selectGpuSeries(group.label)}
          >
            {group.label.replace(" Series", "")}
          </FilterChip>
        ))}
        {groups.length > modern.length ? (
          <Button
            className="pc-options-more"
            aria-expanded={showOlder}
            onClick={() => setShowOlder(!showOlder)}
          >
            {showOlder ? "접기" : "옵션 더보기"}
          </Button>
        ) : null}
      </FilterRow>
      {active ? (
        <FilterRow label="세부 칩셋">
          <FilterChip
            selected={!models.length}
            onClick={() => store.selectGpuSeries(active.label)}
          >
            시리즈 전체
          </FilterChip>
          {active.models.map((model) => (
            <FilterChip
              key={model}
              selected={models.includes(model)}
              onClick={() => store.selectGpuModel(model)}
            >
              {model}
            </FilterChip>
          ))}
        </FilterRow>
      ) : null}
    </div>
  );
}

function ChosenFilters({ type, chosen }) {
  const store = useStore();
  return (
    <div className="pc-active-filters" id="activeProductFilters">
      <span>선택 조건 {chosen.length}</span>
      {chosen.map(({ key, value, label }) => (
        <Button
          key={key + value}
          className="pc-active-chip"
          aria-label={`${label} 조건 해제`}
          onClick={() => store.toggleFilter(type, key, value)}
        >
          {label}
          <Icon name="close" size={13} />
        </Button>
      ))}
    </div>
  );
}

function Filters({ type }) {
  const { state, store } = useApp([
    "builderFilters",
    "productFacets",
    "browse",
    "catalogs",
    "productQuery",
    "productSource",
    "productSort",
  ]);
  const [open, setOpen] = useState(true);
  const [showAll, setShowAll] = useState(false);
  const { filterValues, builderFilterDefs } = store.domain();
  const groups = builderFilterDefs(type);
  const primary =
    PRIMARY_FILTERS[type] ||
    groups.slice(0, PRIMARY_COUNT).map(({ key }) => key);
  const shown = groups.filter(
    ({ key }) =>
      showAll || primary.includes(key) || filterValues(type, key).length,
  );
  const labelOf = (key, value) =>
    groups
      .find((group) => group.key === key)
      ?.options.find((option) => option[0] === value)?.[1] || value;
  const chosen = Object.entries(state.builderFilters[type] || {}).flatMap(
    ([key, values]) =>
      values.map((value) => ({ key, value, label: labelOf(key, value) })),
  );
  return (
    <div className="pc-filters">
      <div className="pc-filter-heading">
        <Button
          className="pc-filter-toggle"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          상세 조건
          <Icon name="down" size={16} />
        </Button>
        <span>항목 간 조건을 함께 적용해요</span>
        <Button
          className="pc-text-button"
          id="resetProductFiltersBtn"
          onClick={store.resetFilters}
        >
          <Icon name="reset" size={14} />
          초기화
        </Button>
      </div>
      {open ? (
        <div className="pc-filter-body" id="builderFilters">
          {shown.map((group) =>
            type === "gpu" && group.key === "model" ? (
              <GraphicsSeries key="gpu" />
            ) : (
              <FilterGroup key={type + group.key} group={group} type={type} />
            ),
          )}
          {groups.length > primary.length ? (
            <Button
              className="pc-extra-filters"
              aria-expanded={showAll}
              onClick={() => setShowAll(!showAll)}
            >
              {showAll
                ? "주요 조건만 보기"
                : `상세 항목 ${groups.length - primary.length}개 더보기`}
              <Icon name="down" size={14} />
            </Button>
          ) : null}
        </div>
      ) : null}
      {chosen.length ? <ChosenFilters type={type} chosen={chosen} /> : null}
    </div>
  );
}

export default React.memo(Filters);
