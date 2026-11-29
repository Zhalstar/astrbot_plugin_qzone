import { bridge } from "./api.js";

export function t(key, values = {}) {
  return (bridge?.t(`views.dashboard.${key}`, key) ?? key)
    .replace(/\{(\w+)\}/g, (match, name) => values[name] ?? match);
}

export function applyStaticText(locale) {
  document.documentElement.lang = locale;
  document.title = t("title");
  for (const [dataName, attribute] of [
    ["text", null],
    ["placeholder", "placeholder"],
    ["label", "aria-label"],
    ["title", "title"],
  ]) {
    for (const element of document.querySelectorAll(`[data-${dataName}]`)) {
      const value = t(element.dataset[dataName]);
      if (attribute) element.setAttribute(attribute, value);
      else element.textContent = value;
    }
  }
}

export function formatTime(value) {
  const timestamp = Number(value);
  const date = new Date(timestamp * 1000);
  return timestamp && Number.isFinite(date.getTime())
    ? date.toLocaleString(bridge.getLocale(), {
      month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
    })
    : t("unknownTime");
}
