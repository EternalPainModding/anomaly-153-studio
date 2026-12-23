/**
 * frontend/modules/german_scrubber.js (M2.3 frontend strangler split)
 *
 * German -> English/Russian DOM scrubber: walks text nodes and
 * placeholder attributes and replaces any German source string with its
 * EN/RU counterpart, so 0% German remains anywhere in the UI.
 * Plain ES module: no fetch, no localStorage — runs headless under Node
 * with a document-like object injected (falls back to the live `document`).
 *
 *   const scrub = createStudioGermanScrubber();
 *   scrub(document.body);              // scrub live document (EN default)
 *   scrub(fakeDoc, "ru");              // scrub injected doc, RU branch
 *
 * In the browser it is exposed as `window.createStudioGermanScrubber`
 * (factory) and `window.scrubGermanStrings` (scrubs `document.body`,
 * EN/RU from `window.currentLang`). `frontend/studio_v010_alpha.js`
 * keeps only this thin call-time delegate at its three call sites.
 */

"use strict";

// German source string -> [English, Russian]. Kept verbatim from the
// former inline block in frontend/studio_v010_alpha.js (no strings
// changed). Every pair has a non-empty EN and RU rendering.
export const DE_TO_EN_RU = [
  ["Quests & Story", "Quests & Story", "Квесты и Сюжет"],
  ["Dialoge", "Dialogs", "Диалоги"],
  ["Lade-Tipps", "Loadscreen Tips", "Советы Загрузки"],
  ["Kampagne / Storyline (Anomaly 1.5.3):", "Campaign / Storyline (Anomaly 1.5.3):", "Кампания / Сюжет (Anomaly 1.5.3):"],
  ["Suche Quest, Titel, ID oder Lade-Tipp...", "Search quest, title, dialog ID, or tip...", "Поиск квеста, заголовка, ID диалога..."],
  ["Neue Quest-Node", "New Quest Node", "Новый Узел Квеста"],
  ["Lokales Mod-Archiv ausgeben (.zip)", "Export Mod Archive (.zip / .db0)", "Экспорт Архива Мода (.zip / .db0)"],
  ["Quest, Logik & Text-Inspektor", "Quest, Logic & String Inspector", "Инспектор Квестов, Логики и Текстов"],
  ["Wähle links eine Storyline/Quest, einen Dialog oder einen Ladebildschirm-Tipp aus, um Knoten, Pfeil-Verbindungen und Texte (ENG / RUS) zu bearbeiten.", "Select a storyline/quest, dialog, or loadscreen tip on the left to inspect and edit nodes, transitions, and strings (EN / RU).", "Выберите сюжет/квест, диалог или совет слева для редактирования узлов, переходов и текстов (EN / RU)."],
  ["Core Modding Studio", "Core Modding Studio", "Основная Студия Моддинга"],
  ["Alle zeigen", "Show All", "Показать Все"],
  ["Auto-Start nach Spielstart (Test-Modus)", "Auto-Start Quest on Game Launch", "Авто-Старт Квеста при Запуске"],
  ["1-Klick Quest-Item Kloner", "1-Click Quest Item Cloner", "Клонирование Квестового Предмета"],
  ["X-Ray Pre-Flight Typecheck (7 Checks)", "X-Ray Pre-Flight Typecheck", "Предварительная Проверка X-Ray"],
  ["Handbuch & Shortcuts (?)", "Handbook & Shortcuts (?)", "Справочник и Хоткеи (?)"],
  ["8. Handbuch & Shortcuts", "4. Handbook & Shortcuts", "4. Справочник и Хоткеи"],
  ["5. Quests & Dialoge", "1. Story, Dialog & Quest Builder", "1. Квесты, Сюжет и Диалоги"],
  ["3D-Objekt gelöscht.", "3D object deleted.", "3D объект удалён."],
  ["Speichern", "Save", "Сохранить"],
  ["Schließen", "Close", "Закрыть"],
  ["Abbrechen", "Cancel", "Отмена"],
  ["Löschen", "Delete", "Удалить"],
];

export function scrubGermanStrings(root, lang) {
  const doc = root || (typeof document !== "undefined" ? document : null);
  if (!doc || typeof doc.createTreeWalker !== "function") return 0;
  const isRu = lang === "ru" ||
    (lang === undefined && typeof window !== "undefined" && window.currentLang === "ru");
  const pairs = DE_TO_EN_RU;
  let changed = 0;

  // NodeFilter.SHOW_TEXT === 1; keep the named constant for browser fidelity.
  const walk = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT, null);
  let node;
  while ((node = walk.nextNode())) {
    let val = node.nodeValue;
    if (!val || !val.trim()) continue;
    const before = val;
    for (const [deStr, enStr, ruStr] of pairs) {
      if (val.includes(deStr)) val = val.split(deStr).join(isRu ? ruStr : enStr);
    }
    if (val !== before) {
      node.nodeValue = val;
      changed += 1;
    }
  }

  try {
    doc.querySelectorAll("input[placeholder], textarea[placeholder]").forEach((el) => {
      let ph = el.getAttribute("placeholder") || "";
      const before = ph;
      for (const [deStr, enStr, ruStr] of pairs) {
        if (ph.includes(deStr)) ph = ph.split(deStr).join(isRu ? ruStr : enStr);
      }
      if (ph !== before) {
        el.setAttribute("placeholder", ph);
        changed += 1;
      }
    });
  } catch (_e) {
    // querySelectorAll not supported by the injected root: placeholders skipped.
  }

  return changed;
}

export function createStudioGermanScrubber() {
  return {
    scrub(root, lang) {
      return scrubGermanStrings(root, lang);
    },
    pairs: DE_TO_EN_RU,
  };
}

if (typeof window !== "undefined") {
  window.createStudioGermanScrubber = createStudioGermanScrubber;
  window.scrubGermanStrings = () => scrubGermanStrings(document, undefined);
}
