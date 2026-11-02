// 운영보고서 목업의 하루 값(설비-일 발전량·이용률·SMP·기상). 숫자는 모두 가짜 값이다(저장소 규칙 5번).
// 같은 날짜면 언제나 같은 값이라 주간·월간 목업 보고서의 같은 날 값이 서로 맞는다.
// 목업 서버 역할이라 합계·평균을 여기서 만든다(화면 코드는 계산하지 않는다).
import { addDays } from "../lib/dataDates.js";
import { ALL_FACILITY_IDS, DATA_MIN } from "../lib/facilities.js";

const START = { "BR-PV06": "2026-04-01", "BR-PV07": "2026-04-01" };
const CAP_KW = { "BR-PV01": 500, "BR-PV03": 900, "BR-PV04": 450, "BR-PV05": 1100, "BR-PV06": 600, "BR-PV07": 650, "SB-PV01": 2800, "SB-PV02": 1100 }; // 가짜 용량
export const WEEKDAY = ["일", "월", "화", "수", "목", "금", "토"];
export const H1 = ["2025-01-01", "2025-06-30"];
const MINUS = "−";

export const capKw = (id) => CAP_KW[id];
export const startOf = (id) => START[id] ?? DATA_MIN;
export const liveOn = (ids, date) => ids.filter((id) => startOf(id) <= date);

// 같은 씨앗이면 같은 값을 내는 의사 난수
export function rng(seed) {
  let h = 2166136261;
  for (const c of seed) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return () => {
    h += 0x6d2b79f5;
    let t = h;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export const fmt = (v, d) => Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
export const num = (value, unit, d, displayUnit = unit) => ({ value, unit, display: (value < 0 ? MINUS : "") + fmt(value, d), display_unit: displayUnit });
export const won = (value) => ({ value, unit: "원", display: fmt(value / 10000, 1), display_unit: "만 원" }); // 월간 추정 정산액: 만 원 소수 1자리
export const none = (unit, display, reason) => ({ value: null, unit, display, display_unit: null, reason });
export function change(cur, prev, unit = "%") {
  const v = unit === "%" ? ((cur - prev) / prev) * 100 : cur - prev;
  return { value: v, unit, display: (v > 0 ? "+" : v < 0 ? MINUS : "") + fmt(v, 2), display_unit: unit };
}
export const sum = (xs) => xs.reduce((a, b) => a + b, 0);
export const mean = (xs) => (xs.length ? sum(xs) / xs.length : 0);
export const dot = (d) => d.replaceAll("-", ".");
export const weekdayOf = (d) => WEEKDAY[new Date(`${d}T00:00:00Z`).getUTCDay()];
export const dayLabel = (d) => `${dot(d)}(${weekdayOf(d)})`;
export const datesIn = (start, end) => {
  const out = [];
  for (let d = start; d <= end; d = addDays(d, 1)) out.push(d);
  return out;
};
const dayIndex = (d) => Math.round((Date.parse(d) - Date.parse(DATA_MIN)) / 86400000);

// 하루 전체 설비 값. 행 누락은 9일에 한 번, 0 기록은 23일에 한 번(설비는 돌아가며).
const cache = new Map();
function allOn(date) {
  if (cache.has(date)) return cache.get(date);
  const r = rng(`d-${date}`);
  const sky = 0.25 + r() * 0.75;
  const smp = Math.round((95 + r() * 60) * 100) / 100;
  const live = liveOn(ALL_FACILITY_IDS, date);
  const k = dayIndex(date);
  const missId = k % 9 === 4 ? live[Math.floor(k / 9) % live.length] : null;
  const zeroId = k % 23 === 11 ? live[(k * 7) % live.length] : null;
  const cells = Object.fromEntries(live.map((id) => {
    if (id === missId) return [id, { id, missing: true }];
    const zero = id === zeroId;
    const cf = zero ? 0 : 0.2 * sky * (0.85 + rng(`${id}-${date}`)() * 0.25);
    return [id, { id, zero, cf: cf * 100, mwh: (CAP_KW[id] * 24 * cf) / 1000 }];
  }));
  const out = { date, smp, cells };
  cache.set(date, out);
  return out;
}

// 고른 설비의 하루 값: { date, smp, cells: [...], expected }
export function day(date, ids) {
  const a = allOn(date);
  const live = liveOn(ids, date);
  return { date, smp: a.smp, cells: live.map((id) => a.cells[id]), expected: live.length };
}
export const days = (start, end, ids) => datesIn(start, end).map((d) => day(d, ids));

export const recorded = (d) => d.cells.filter((c) => !c.missing);
export const genOf = (ds) => sum(ds.map((d) => sum(recorded(d).map((c) => c.mwh))));
export const wonOf = (ds) => sum(ds.flatMap((d) => recorded(d).map((c) => c.mwh * 1000 * d.smp)));
export const cfOf = (ds) => mean(ds.flatMap((d) => recorded(d).map((c) => c.cf)));
export const smpOf = (ds) => mean(ds.map((d) => d.smp));

// 기상(일사·강수). 2026년은 미제공, 일사는 2024-03-07부터 관측
export function weather(date) {
  if (date >= "2026-01-01") {
    const nope = (unit) => ({ value: null, unit, display: "미제공", status: "not_provided" });
    return { irradiance: nope("MJ/m²"), precipitation: nope("mm") };
  }
  const r = rng(`wx-${date}`);
  const irr = Math.round((4 + r() * 22) * 100) / 100;
  const rain = r() < 0.3 ? Math.round(r() * 200) / 10 : 0;
  return {
    irradiance: date < "2024-03-07" ? { value: null, unit: "MJ/m²", display: "관측 전", status: "before_observation" } : { value: irr, unit: "MJ/m²", display: fmt(irr, 2), status: "ok" },
    precipitation: { value: rain, unit: "mm", display: fmt(rain, 1), status: "ok" },
  };
}

// 행 누락·0 기록과 알림(확인 요청 2종 + 2025년 상반기 단위 보정 정보)
export function eventsOf(ds, ids, start, end) {
  const missing = ds.flatMap((d) => d.cells.filter((c) => c.missing).map((c) => ({ facility_id: c.id, date: d.date })));
  const zeros = ds.flatMap((d) => d.cells.filter((c) => c.zero).map((c) => ({ facility_id: c.id, date: d.date })));
  const one = (type, label) => (x) => ({ alert_id: `MOCK-${type}-${x.facility_id}-${x.date.replaceAll("-", "")}`, type, type_label: label, level: "확인 요청", facility_id: x.facility_id, start: x.date, end: x.date, days_in_period: 1, days_total: 1 });
  const h1Days = ds.filter((d) => d.date >= H1[0] && d.date <= H1[1]).length;
  const items = [
    ...missing.map(one("MISSING_ROW", "발전량 행 누락")),
    ...zeros.map(one("ZERO_GEN", "발전량 0 기록")),
    ...(start <= H1[1] && end >= H1[0] ? ids.filter((id) => startOf(id) <= H1[1]).map((id) => ({
      alert_id: `MOCK-UNIT_CORRECTED-${id}`, type: "UNIT_CORRECTED", type_label: "2025년 상반기 단위 불일치 구간 보정", level: "정보",
      facility_id: id, start: H1[0], end: H1[1], days_in_period: h1Days, days_total: 181,
    })) : []),
  ];
  const byLevel = { "확인 요청": items.filter((a) => a.level === "확인 요청").length, 정보: items.filter((a) => a.level === "정보").length };
  return { missing, zeros, items, byLevel };
}

// 계약 공통 칸
export const CAVEAT = {
  UNIT_CORRECTED_2025H1: "2025-01-01~2025-06-30 발전량은 2025년 상반기 단위 불일치 구간 보정값(원본 ÷1,000)입니다.",
  NO_IRRADIANCE_BEFORE_2024_03: "일사는 2024-03-07부터 관측값이 있습니다. 그 이전은 관측 전입니다.",
  NO_WEATHER_2026: "2026년 기상(일사·강수)은 제공 데이터에 없습니다.",
  SHORT_HISTORY_FACILITY: "BR-PV06·BR-PV07은 2026-04-01부터 기록이 있습니다.",
  ESTIMATED_SETTLEMENT: "추정 정산액은 일별 발전량 × 일별 SMP 주간평균(06~18시)의 합이며, 실제 정산과 다른 근사치입니다.",
  CAPACITY_FACTOR_SIMPLE: "이용률 = 발전량 ÷ 설비용량 ÷ 24이며, 방위·경사·인버터 손실을 반영하지 않습니다. 평균 이용률은 설비-일 단순평균입니다.",
  ZERO_OR_MISSING_DAYS: "계산에 쓴 기간에 발전량 0 기록 또는 행이 없는 날이 있습니다. 행이 없는 날은 보간하지 않았고, 원인은 제공 데이터로 확인할 수 없습니다.",
};
export const FIXED_LIMITS = [
  "추정 정산액(주간 SMP 기준 근사)은 실제 정산과 다른 근사치입니다.",
  "설비 고장 이력·정비 기록·실제 정산 실적은 제공 데이터에 없습니다.",
  "행이 없는 날은 보간하지 않으며, 0 기록과 구분합니다.",
  "원인은 판정하지 않습니다(과거 일별 데이터 분석).",
];
export const ATTRIBUTION = "본 프로젝트는 한국중부발전·기상청·한국전력거래소가 공개한 데이터를 활용하여, ㈜에임위드의 멘토링으로 수행한 경기AI멤버십 채용연계교육 PoC입니다.";

export function basisOf(basis, generatedAt) {
  const replay = basis.mode === "replay";
  return {
    mode: basis.mode, data_until: basis.publicUntil, generated_at: generatedAt,
    calc_files: { "01_보령태양광_발전량_일별.csv": "1".repeat(64), "02_보령ASOS_일별집계.csv": "2".repeat(64), "03_SMP_육지_일별집계_시간별포함.csv": "3".repeat(64), "04_통합_설비일별_발전x기상xSMP.csv": "4".repeat(64) },
    alerts: { source: replay ? "replay" : "monitoring", load_id: replay ? null : "MOCK-LOAD", replay_generation: replay ? basis.replayGeneration ?? 1 : null, rule_version: "alert-rule-0.1", external_data: false },
    versions: { calc: "report-calc-0.1", alert_rule: "alert-rule-0.1", body_schema: "1.0", template: "report-tpl-0.1" },
    report_key: "0".repeat(64), // 목업: 고유 키는 계산하지 않는다
  };
}

// 검증 결과: 목업은 검증을 실제로 돌리지 않으므로 모두 "미실행"(통과로 보이지 않게). 결과·상세는 be·data 연결 뒤 채워진다.
export function verificationOf() {
  const notRun = (check, label) => ({ check, label, result: "not_run", detail: { reason: "목업 본문 · 검증 실행 안 함" } });
  return [
    notRun("input_check", "입력 검사(중복·SMP 값·결합키·행 수)"),
    notRun("row_check_04", "04 행별 대조(짝수 반올림 정확 일치)"),
    notRun("aggregate_check", "집계 연결 검사(행·설비·본문 합계, 차이 0.01원 미만)"),
    notRun("csv_hash", "제공 CSV 해시 대조"),
    notRun("future_data_block", "미래 자료 차단"),
    notRun("duplicate_key", "동시 생성 중복(고유 키)"),
  ];
}

// 설비별 실적 한 줄(기간 값 + 비교 기간 대비 증감)
export function facilityRow(id, ds, prevDs, end, names) {
  const mine = ds.flatMap((d) => d.cells.filter((c) => c.id === id));
  const rec = mine.filter((c) => !c.missing);
  const g = sum(rec.map((c) => c.mwh));
  const pg = prevDs ? sum(prevDs.flatMap((d) => d.cells.filter((c) => c.id === id && !c.missing).map((c) => c.mwh))) : 0;
  return {
    facility_id: id, name: names[id], hq: id.startsWith("SB") ? "신보령" : "보령",
    capacity: num(CAP_KW[id], "kW", 0), capacity_record_date: end,
    generation: num(g, "MWh", 3), capacity_factor: rec.length ? num(mean(rec.map((c) => c.cf)), "%", 2) : none("%", "—", "기록 없음"),
    days_recorded: rec.length, days_expected: mine.length, zero_days: rec.filter((c) => c.zero).length, missing_days: mine.length - rec.length,
    change: prevDs && pg > 0 ? change(g, pg) : null,
  };
}
