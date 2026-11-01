// 홈 "자주 하는 질문": 템플릿 + 이 브라우저 저장(사용자별). 다른 브라우저·기기와 맞춰지지 않는다.
// - 공개 평가 문항 문구·ID를 쓰지 않고, [설비]·[기간] 기본값 조합을 고정하지 않는다(저장소 규칙 5번).
//   기본 문장을 바꾸면 공개 문항과의 유사도(정규화 + 문자열 유사도, 팀 기준 0.8 미만)를 다시 확인한다.
// - 누르면 입력창만 채우고 바로 묻지 않는다. 문장은 글자로만 다룬다(HTML·스크립트로 해석하지 않음).
import { facilityText } from "./facilities.js";

export const TOKENS = ["[설비]", "[기간]"];
export const TITLE_MAX = 50;
export const BODY_MAX = 200;
export const PRESET_MAX = 12;
const SCHEMA = 1;
const KEY = (user) => `watt_home_presets:${user || "anonymous"}`;

export const DEFAULT_PRESETS = [
  { id: "d-gen", title: "발전량 비교", body: "[기간]의 [설비] 발전량을 이전 기간과 비교해 주세요.", visible: true },
  { id: "d-cf", title: "설비별 이용률", body: "[기간] 동안 [설비]의 이용률을 설비별로 비교해 주세요.", visible: true },
  { id: "d-settle", title: "추정 정산액", body: "[기간] [설비]의 추정 정산액 합계를 알려 주세요.", visible: true },
  { id: "d-zero", title: "0 기록·누락", body: "[기간] 동안 [설비]에서 발전량이 0이거나 기록이 없는 날이 있었나요?", visible: true },
  { id: "d-irr", title: "일사와 발전량", body: "[기간] 일사량과 [설비] 발전량을 날짜별로 비교해 주세요.", visible: true },
  { id: "d-smp", title: "SMP 추이", body: "[기간] SMP 주간평균 추이를 요약해 주세요.", visible: true },
];

export const cloneDefaults = () => DEFAULT_PRESETS.map((p) => ({ ...p }));

export function presetErrors(p) {
  const errors = [];
  const title = (p.title ?? "").trim();
  const body = (p.body ?? "").trim();
  if (!title) errors.push("제목을 입력해 주세요.");
  if (title.length > TITLE_MAX) errors.push(`제목은 ${TITLE_MAX}자까지예요.`);
  if (!body) errors.push("질문 내용을 입력해 주세요.");
  if (body.length > BODY_MAX) errors.push(`질문 내용은 ${BODY_MAX}자까지예요.`);
  const unknown = [...new Set((body.match(/\[[^\]]*\]/g) ?? []).filter((t) => !TOKENS.includes(t)))];
  if (unknown.length) errors.push(`쓸 수 있는 토큰은 ${TOKENS.join(" · ")}뿐이에요: ${unknown.join(", ")}`);
  return errors;
}

// 저장본 읽기. 형식이 깨졌거나 버전이 다르면 기본값으로 되돌리고 recovered=true 를 돌려준다.
export function loadPresets(user) {
  let raw = null;
  try {
    raw = localStorage.getItem(KEY(user));
  } catch {
    return { items: cloneDefaults(), recovered: false, stored: false };
  }
  if (!raw) return { items: cloneDefaults(), recovered: false, stored: false };
  try {
    const parsed = JSON.parse(raw);
    if (parsed?.schema !== SCHEMA || !Array.isArray(parsed.items)) throw new Error("schema");
    const seen = new Set();
    const items = parsed.items
      .filter((p) => p && typeof p.id === "string" && typeof p.title === "string" && typeof p.body === "string")
      .filter((p) => !seen.has(p.id) && seen.add(p.id))
      .map((p) => ({ id: p.id, title: p.title.slice(0, TITLE_MAX), body: p.body.slice(0, BODY_MAX), visible: p.visible !== false }))
      .filter((p) => presetErrors(p).length === 0)
      .slice(0, PRESET_MAX);
    if (!items.length) throw new Error("empty");
    return { items, recovered: items.length !== parsed.items.length, stored: true };
  } catch {
    return { items: cloneDefaults(), recovered: true, stored: false };
  }
}

export function savePresets(user, items) {
  try {
    localStorage.setItem(KEY(user), JSON.stringify({ schema: SCHEMA, items }));
    return true;
  } catch {
    return false; // 저장 못 해도 이번 화면에서는 쓴다
  }
}

export function clearPresets(user) {
  try {
    localStorage.removeItem(KEY(user));
  } catch {
    /* 지울 수 없어도 기본값으로 보인다 */
  }
}

// 토큰 채우기. scope = { facilityIds, start, end }, allIds = 지금 고를 수 있는 설비 전체
export function fillTemplate(body, scope, allIds) {
  return body
    .replaceAll("[설비]", facilityText(scope.facilityIds, allIds))
    .replaceAll("[기간]", `${scope.start} ~ ${scope.end}`);
}
