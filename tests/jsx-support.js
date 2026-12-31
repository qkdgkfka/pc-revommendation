// Lets tests import components: Node reads neither JSX nor style sheets by itself.
import { registerHooks } from "node:module";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { transformSync } from "rolldown/utils";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

registerHooks({
  load(url, context, nextLoad) {
    if (url.endsWith(".css"))
      return { format: "module", source: "", shortCircuit: true };
    if (url.endsWith(".jsx")) {
      const path = fileURLToPath(url);
      return {
        format: "module",
        source: transformSync(path, readFileSync(path, "utf8"), {
          jsx: { runtime: "classic" },
        }).code,
        shortCircuit: true,
      };
    }
    return nextLoad(url, context);
  },
});

export const render = (component, props) =>
  renderToStaticMarkup(React.createElement(component, props));
