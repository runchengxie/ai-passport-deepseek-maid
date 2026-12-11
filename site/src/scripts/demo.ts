import { en, zh, type Copy } from "./catalog";
import {
  initialState,
  pressOK,
  finishThinking,
  finishSpeaking,
  openSettings,
  moveSelection,
  readPreferences,
  resolveTheme,
  type Locale,
  type Theme,
} from "./model";
const get = <T extends HTMLElement>(id: string): T => {
  const node = document.getElementById(id);
  if (!node) throw Error(`Missing demo element: ${id}`);
  return node as T;
};
let storage: Storage | null = null;
try {
  storage = localStorage;
} catch {}
const prefs = readPreferences(storage);
let locale: Locale = prefs.locale,
  theme: Theme = prefs.theme;
let state = initialState(),
  timer: ReturnType<typeof setTimeout> | undefined;
const system = matchMedia("(prefers-color-scheme: dark)");
const copy = (): Copy => (locale === "zh" ? zh : en);
function save(key: string, value: string) {
  try {
    storage?.setItem(`passport-demo.${key}`, value);
  } catch {}
}
function applyTheme() {
  const resolved = resolveTheme(theme, system.matches);
  document.documentElement.dataset.theme = resolved;
  document
    .querySelector('meta[name="theme-color"]')
    ?.setAttribute("content", resolved === "dark" ? "#101d23" : "#f3f5ef");
  get<HTMLSelectElement>("theme").value = theme;
}
function render() {
  if (timer) clearTimeout(timer);
  const c = copy();
  document.title = c.pageTitle;
  document.documentElement.lang = locale === "zh" ? "zh-CN" : "en";
  document.querySelectorAll<HTMLElement>("[data-i18n]").forEach((node) => {
    const key = node.dataset.i18n as keyof Copy;
    if (key in c) node.textContent = c[key];
  });
  document.querySelectorAll<HTMLElement>("[data-label]").forEach((node) => {
    const key = node.dataset.label as keyof Copy;
    if (key in c) node.setAttribute("aria-label", c[key]);
  });
  document.querySelectorAll<HTMLImageElement>("[data-alt]").forEach((node) => {
    node.alt = c[node.dataset.alt as keyof Copy];
  });
  document.querySelectorAll<HTMLAnchorElement>("[data-doc]").forEach((node) => {
    node.href = `https://github.com/runchengxie/ai-passport-deepseek-maid/blob/main/docs/${node.dataset.doc}${locale === "zh" ? ".zh-CN" : ""}.md`;
  });
  get<HTMLSelectElement>("language").value = locale;
  get("language").setAttribute("aria-label", c.language);
  get("theme").setAttribute("aria-label", c.theme);
  const menu = state.phase === "settings";
  get("settings-card").hidden = menu === false;
  get("screen-card").hidden = menu;
  get("character-area").hidden = menu;
  get("device-screen").dataset.phase = state.phase;
  get("link-label").textContent = state.transport === "wifi" ? c.wifi : c.usb;
  const titles = {
    idle: c.ready,
    listening: c.listening,
    thinking: c.thinking,
    speaking: c.speaking,
    settings: c.settings,
  };
  get("screen-state").textContent = titles[state.phase];
  const texts = {
    idle: c.idleText,
    listening: c.listenText,
    thinking: c.thinkText,
    speaking: [c.answer0, c.answer1, c.answer2][state.reply]!,
    settings: "",
  };
  get("screen-text").textContent = texts[state.phase];
  const hints = {
    idle: c.hintIdle,
    listening: state.automatic ? c.hintAuto : c.hintListen,
    thinking: c.hintThink,
    speaking: c.hintSpeak,
    settings: c.hintMenu,
  };
  get("screen-hint").textContent = hints[state.phase];
  const rows = [
    `${c.wake}: ${state.wake ? c.on : c.off}`,
    `${c.auto}: ${state.automatic ? c.on : c.off}`,
    `${c.link}: ${state.transport === "wifi" ? c.wifi : c.usb}`,
    c.back,
  ];
  const status = menu
    ? `${c.settings}: ${rows[state.selection]}`
    : `${titles[state.phase]}: ${texts[state.phase]}`;
  if (get("demo-status").textContent !== status)
    get("demo-status").textContent = status;
  get("settings-rows").replaceChildren(
    ...rows.map((text, i) => {
      const row = document.createElement("div");
      row.className = `setting-row${i === state.selection ? " selected" : ""}`;
      row.textContent = text;
      return row;
    }),
  );
  updateCharacterMotion();
  const turn = state.turn;
  if (state.phase === "listening" && state.automatic)
    timer = setTimeout(() => {
      if (state.turn === turn && state.phase === "listening") {
        state = pressOK(state);
        render();
      }
    }, 2400);
  if (state.phase === "thinking")
    timer = setTimeout(() => {
      state = finishThinking(state, turn);
      render();
    }, 1100);
  if (state.phase === "speaking")
    timer = setTimeout(() => {
      state = finishSpeaking(state, turn);
      render();
    }, 6500);
}
get("key-ok").addEventListener("click", () => {
  state = pressOK(state);
  render();
});
get("key-up").addEventListener("click", () => {
  state = moveSelection(state, -1);
  render();
});
get("key-down").addEventListener("click", () => {
  state = moveSelection(state, 1);
  render();
});
get("open-settings").addEventListener("click", () => {
  state = openSettings(state);
  render();
  get("key-ok").focus();
});
get("reset-demo").addEventListener("click", () => {
  const turn = state.turn + 1;
  state = { ...initialState(), turn };
  render();
});
get<HTMLSelectElement>("language").addEventListener("change", (e) => {
  locale = (e.target as HTMLSelectElement).value === "zh" ? "zh" : "en";
  save("locale", locale);
  render();
});
get<HTMLSelectElement>("theme").addEventListener("change", (e) => {
  const value = (e.target as HTMLSelectElement).value;
  theme = value === "light" || value === "dark" ? value : "system";
  save("theme", theme);
  applyTheme();
});
system.addEventListener("change", () => {
  if (theme === "system") applyTheme();
});
get("badge-demo").addEventListener("keydown", (e) => {
  if (e.key === "ArrowUp" || e.key === "ArrowDown") {
    e.preventDefault();
    state = moveSelection(state, e.key === "ArrowUp" ? -1 : 1);
    render();
  }
});
applyTheme();

const whale = get<HTMLImageElement>("whale");
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
let characterVisible = false;
function updateCharacterMotion() {
  const animate = characterVisible && !document.hidden && !reducedMotion.matches
    && state.phase !== "settings";
  const source = animate ? whale.dataset.animation! : whale.dataset.poster!;
  if (whale.getAttribute("src") !== source) whale.src = source;
}
new IntersectionObserver(([entry]) => {
  characterVisible = entry.isIntersecting;
  updateCharacterMotion();
}).observe(whale);
reducedMotion.addEventListener("change", updateCharacterMotion);
document.addEventListener("visibilitychange", updateCharacterMotion);
whale.addEventListener("error", () => {
  if (whale.getAttribute("src") !== whale.dataset.poster)
    whale.src = whale.dataset.poster!;
});
render();
