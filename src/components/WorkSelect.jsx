import React from "react";
import { useApp } from "../state/context.jsx";
import "./game-picker.css";

export function WorkSelect({ manual = false }) {
  const { state, store } = useApp(["workProfiles", "csWork", "panelWork"]);
  const profiles = Object.entries(state.workProfiles);
  const groups = [...new Set(profiles.map(([, { group }]) => group))];
  return (
    <select
      className={manual ? "custom-game-select" : "gsel"}
      id={manual ? "csWorkSelect" : "panelWorkSelect"}
      aria-label="세부 작업"
      value={manual ? state.csWork : state.panelWork}
      onChange={({ target: { value } }) =>
        store.update(manual ? { csWork: value } : { panelWork: value })
      }
    >
      {groups.map((group) => (
        <optgroup key={group} label={group}>
          {profiles
            .filter(([, profile]) => profile.group === group)
            .map(([key, { name }]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
        </optgroup>
      ))}
    </select>
  );
}
