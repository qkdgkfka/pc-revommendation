// Shared by the browser tests: how Chrome starts and where screenshots go.
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const SCREENSHOTS = new URL("../test-results/", import.meta.url);

export const launchBrowser = () =>
  chromium.launch({ headless: true, channel: "chrome" });

export const screenshotPath = (name) =>
  fileURLToPath(new URL(`${name}.png`, SCREENSHOTS));
