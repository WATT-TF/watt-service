// 월간 운영보고서 목업 본문(계약 v1.0, BE 전달 자료 contract/report_body.schema.json 과 같은 모양).
// 숫자는 모두 가짜 값이다. 하루 값은 mockDays.js(같은 날이면 같은 값)에서 받아 주간 목업과 서로 맞는다.
// 설비 구성이 다른 비교(2026-04 BR-PV06·07 추가)는 공통 설비로 비교한다(v2 2-4).
import { DATA_MIN, FACILITY_NAMES } from "../lib/facilities.js";
import { periodOf, shiftStart } from "../lib/reportPeriods.js";
import {
  ATTRIBUTION, CAVEAT, FIXED_LIMITS, H1, basisOf, cfOf, change, days, eventsOf, facilityRow, fmt, genOf, liveOn,
  none, num, smpOf, verificationOf, won, wonOf,
} from "./mockDays.js";

const monthEnd = (s) => periodOf("monthly", s).end;
const ymDot = (s) => `${s.slice(0, 4)}.${s.slice(5, 7)}`;
const ratio = (a, b) => ({ value: a / b, unit: "배", display: fmt(a / b, 4), display_unit: "배" });
const NA = "비교 불가";

// "약 1억 1,451만 원" / "약 9,792만 원"
function manwon(v) {
  const man = Math.round(v / 10000);
  const eok = Math.floor(man / 10000);
  return eok ? `약 ${eok}억 ${fmt(man % 10000, 0)}만 원` : `약 ${fmt(man, 0)}만 원`;
}

export function monthlyBody({ start, ids, picked, sections, basis, isAuto, generatedAt }) {
  const end = monthEnd(start);
  const year = Number(start.slice(0, 4));
  const pm = shiftStart("monthly", start, -1);
  const py = shiftStart("monthly", start, -12);
  const reason = (label) => `${label} 일부가 제공 데이터 기간(${DATA_MIN}~) 밖이라 비교하지 않았습니다`;

  // 비교 기간. 비교 기간 끝까지 첫 기록이 있는 설비가 이번 설비와 다르면 공통 설비로 비교한다
  const comps = [
    { key: "prev_month", label: "전월", start: pm, end: monthEnd(pm) },
    { key: "prev_year_month", label: "전년 동월", start: py, end: monthEnd(py) },
    { key: "ytd", label: "연 누계", start: `${year}-01-01`, end },
    { key: "prev_year_ytd", label: "전년 동일 누계", start: `${year - 1}-01-01`, end: monthEnd(py) },
  ].map((c) => {
    const available = c.start >= DATA_MIN;
    const set = liveOn(ids, c.end);
    const common = c.key !== "ytd" && set.length !== ids.length ? set : null;
    const n = Math.round((Date.parse(c.end) - Date.parse(c.start)) / 86400000) + 1;
    return { ...c, days: n, available, reason: available ? null : reason(c.label), common_facility_ids: available ? common : null };
  });
  const C = Object.fromEntries(comps.map((c) => [c.key, c]));
  const cmpIds = (key) => C[key].common_facility_ids ?? ids;

  const cur = days(start, end, ids);
  const gen = genOf(cur);
  const settle = wonOf(cur);
  const ytd = C.ytd.available ? days(C.ytd.start, end, ids) : null;
  const pmDays = C.prev_month.available ? days(pm, C.prev_month.end, cmpIds("prev_month")) : null;

  // KPI 비교 한 칸. curDs·prevDs 는 같은 설비 집합으로 만든다
  function kcmp(key, basisKind, measure, d, unit, chUnit = "%") {
    const c = C[key];
    const curSpan = key === "prev_year_ytd" ? [C.ytd.start, end] : [start, end];
    const curDs = days(curSpan[0], curSpan[1], cmpIds(key));
    const dv = (ds, n) => (basisKind === "daily_mean" ? measure(ds) / n : measure(ds));
    const curV = dv(curDs, key === "prev_year_ytd" ? C.ytd.days : (Date.parse(end) - Date.parse(start)) / 86400000 + 1);
    const out = { to: key, basis: basisKind, facility_basis: c.common_facility_ids ? "common" : "all", current: unit === "원" ? won(curV) : num(curV, unit, d) };
    if (!c.available || (key === "prev_year_ytd" && !C.ytd.available)) return { ...out, value: none(unit, NA, c.reason ?? reason(C.ytd.label)), change: none(chUnit, NA, c.reason ?? reason(C.ytd.label)) };
    const prevV = dv(days(c.start, c.end, cmpIds(key)), c.days);
    return { ...out, value: unit === "원" ? won(prevV) : num(prevV, unit, d), change: change(curV, prevV, chUnit) };
  }

  const ev = eventsOf(cur, ids, start, end);
  const lv = ev.byLevel;

  // 본부별: 보령·신보령. 전월 대비는 본부 안 공통 설비 기준
  const hq = ["보령", "신보령"].map((name) => {
    const hids = ids.filter((id) => (name === "신보령") === id.startsWith("SB"));
    if (!hids.length) return null;
    const pset = liveOn(hids, C.prev_month.end);
    const common = pset.length !== hids.length ? pset : null;
    const g = genOf(days(start, end, hids));
    const gCmp = genOf(days(start, end, common ?? hids));
    const pg = C.prev_month.available ? genOf(days(pm, C.prev_month.end, common ?? hids)) : null;
    return {
      hq: name, facility_ids: hids, compare_facility_ids: C.prev_month.available ? common : null,
      generation: num(g, "MWh", 3),
      prev_generation: pg == null ? none("MWh", NA, C.prev_month.reason) : num(pg, "MWh", 3),
      change: pg == null ? none("%", NA, C.prev_month.reason) : change(gCmp, pg),
      ytd_generation: ytd ? num(genOf(days(C.ytd.start, end, hids)), "MWh", 3) : none("MWh", "—", reason(C.ytd.label)),
      share: num((g / gen) * 100, "%", 2),
    };
  }).filter(Boolean);

  // 최근 13개월(당월 포함). 자료가 없는 달은 available=false 이고 0으로 잇지 않는다
  let prevCount = null;
  const trend = Array.from({ length: 13 }, (_, i) => {
    const ms = shiftStart("monthly", start, i - 12);
    const me = monthEnd(ms);
    const ok = ms >= DATA_MIN;
    const count = ok ? liveOn(ids, me).length : 0;
    const changed = ok && prevCount != null && count !== prevCount;
    if (ok) prevCount = count;
    if (!ok) return { month: ms.slice(0, 7), available: false, reason: "제공 데이터 기간 밖", generation: none("MWh", "—", "제공 데이터 기간 밖"), settlement: none("원", "—", "제공 데이터 기간 밖"), facility_count: 0, composition_changed: false };
    const ds = days(ms, me, ids);
    return { month: ms.slice(0, 7), available: true, reason: null, generation: num(genOf(ds), "MWh", 3), settlement: won(wonOf(ds)), facility_count: count, composition_changed: changed };
  });

  // 추정 정산액 변화(당월·전월·전년 동월). 설비는 전월 비교 기준과 같다
  const scIds = cmpIds("prev_month");
  const scRow = (key, label, s, e, ok) => {
    if (!ok) return { key, label, settlement: none("원", NA, C[key].reason), generation: none("MWh", NA, C[key].reason), unit_price: none("원/kWh", NA, C[key].reason), smp_daytime_mean: none("원/kWh", NA, C[key].reason) };
    const ds = days(s, e, scIds);
    const S = wonOf(ds);
    const G = genOf(ds);
    return { key, label, settlement: won(S), generation: num(G, "MWh", 3), unit_price: num(S / (G * 1000), "원/kWh", 2), smp_daytime_mean: num(smpOf(ds), "원/kWh", 2), _S: S, _G: G };
  };
  const rows = [
    scRow("current", `당월(${ymDot(start)})`, start, end, true),
    scRow("prev_month", `전월(${ymDot(pm)})`, pm, C.prev_month.end, C.prev_month.available),
    scRow("prev_year_month", `전년 동월(${ymDot(py)})`, py, C.prev_year_month.end, C.prev_year_month.available),
  ];
  const [r1, r0] = rows;
  const ratios = r0._S
    ? { to: "prev_month", settlement: ratio(r1._S, r0._S), generation: ratio(r1._G, r0._G), unit_price: ratio(r1._S / r1._G, r0._S / r0._G) }
    : { to: "prev_month", settlement: none("배", NA, C.prev_month.reason), generation: none("배", NA, C.prev_month.reason), unit_price: none("배", NA, C.prev_month.reason) };
  rows.forEach((r) => { delete r._S; delete r._G; });

  const usedFrom = [shiftStart("monthly", start, -12), C.prev_year_ytd.start].sort()[0];
  const codes = [
    usedFrom <= H1[1] && end >= H1[0] && "UNIT_CORRECTED_2025H1",
    ids.some((id) => id === "BR-PV06" || id === "BR-PV07") && "SHORT_HISTORY_FACILITY",
    "ESTIMATED_SETTLEMENT",
    "CAPACITY_FACTOR_SIMPLE",
    (ev.missing.length || ev.zeros.length) && "ZERO_OR_MISSING_DAYS",
  ].filter(Boolean);

  const kGen = { key: "generation", label: "월간 발전량", label_note: null, value: num(gen, "MWh", 3), compare: [kcmp("prev_month", "total", genOf, 3, "MWh"), kcmp("prev_month", "daily_mean", genOf, 3, "MWh"), kcmp("prev_year_month", "total", genOf, 3, "MWh")] };
  const kYtd = { key: "ytd_generation", label: "연 누계 발전량", label_note: null, value: ytd ? num(genOf(ytd), "MWh", 3) : none("MWh", "—", reason(C.ytd.label)), compare: [kcmp("prev_year_ytd", "total", genOf, 3, "MWh"), kcmp("prev_year_ytd", "daily_mean", genOf, 3, "MWh")] };
  const kSet = { key: "settlement", label: "추정 정산액", label_note: "주간 SMP 기준 근사", value: won(settle), compare: [kcmp("prev_month", "total", wonOf, 1, "원")] };

  // 요약 3문장(v2.1 9-5 월간 틀). 비교할 수 없으면 증감을 만들지 않고 사유를 쓴다
  const Y = start.slice(0, 4);
  const M = Number(start.slice(5, 7));
  const dir = (c) => (c.value > 0 ? "증가" : "감소");
  const pct = (c) => `${fmt(c.value, 2)}%`;
  const base = (key) => (C[key].common_facility_ids ? `(공통 설비 ${C[key].common_facility_ids.length}기 기준)` : "");
  const [gPm, gPmDay, gPy] = kGen.compare.map((c) => c.change);
  let s1 = `${Y}년 ${M}월 발전량은 ${fmt(gen, 3)} MWh`;
  if (gPm.value == null) s1 += "이며, 전월·전년 동월 자료가 없어 비교하지 않았습니다.";
  else if (gPy.value == null) s1 += `로 전월${base("prev_month")}보다 ${pct(gPm)}(일평균 기준 ${pct(gPmDay)}) ${dir(gPm)}했고, 전년 동월 자료가 없어 전년과 비교하지 않았습니다.`;
  else s1 += `로 전월${base("prev_month")}보다 ${pct(gPm)}(일평균 기준 ${pct(gPmDay)}) ${dir(gPm)}, 전년 동월${base("prev_year_month")}보다 ${pct(gPy)} ${dir(gPy)}했습니다.`;
  const sPm = kSet.compare[0].change;
  const price = rows[0].unit_price.display;
  const s2 = sPm.value == null
    ? `추정 정산액(주간 SMP 기준 근사)은 ${manwon(settle)}이며, 추정 정산단가는 ${price}원/kWh입니다.`
    : `추정 정산액(주간 SMP 기준 근사)은 ${manwon(settle)}으로 전월${base("prev_month")}보다 ${pct(sPm)} ${dir(sPm)}했고, 추정 정산단가는 ${price}원/kWh입니다.`;
  const s3 = lv["확인 요청"] ? `확인 요청 ${lv["확인 요청"]}건·정보 ${lv["정보"]}건이 있으며, 원인은 제공 데이터로 확인할 수 없습니다.` : "확인 요청 알림은 없습니다.";

  return {
    schema_version: "1.0",
    kind: "monthly",
    title: `보령·신보령 태양광 월간 운영실적 — ${Y}년 ${M}월 [목업 · 가짜 값]`,
    period: { start, end, days: Number(end.slice(8)) },
    comparisons: comps,
    facilities: { rule: "first_record_on_or_before_end", ids, count: ids.length, label: picked ? `${ids.length}기(선택)` : `${ids.length}기(종료일까지 기록 확인)` },
    sections: { included: sections, excluded: ["facility"].filter((s) => !sections.includes(s)), always: ["summary", "header_basis", "checks", "basis_detail", "limits", "sources"] },
    basis: basisOf(basis, generatedAt),
    summary_sentences: [s1, s2, s3],
    kpis: [
      kGen,
      kYtd,
      { key: "capacity_factor", label: "평균 이용률", label_note: "설비-일 단순평균", value: num(cfOf(cur), "%", 2), compare: [kcmp("prev_month", "total", cfOf, 2, "%", "%p")] },
      kSet,
      { key: "smp_daytime_mean", label: "SMP 주간평균의 월평균", label_note: "날짜별 단순평균", value: num(smpOf(cur), "원/kWh", 2), compare: [{ ...kcmp("prev_month", "total", smpOf, 2, "원/kWh"), facility_basis: "all" }] }, // SMP 는 설비와 무관
      { key: "alerts", label: "확인 요청", label_note: "정보 알림은 따로 셈", value: num(lv["확인 요청"], "건", 0), secondary: { label: "정보", value: num(lv["정보"], "건", 0) }, compare: [] },
    ],
    daily: null,
    facility_table: ids.map((id) => facilityRow(id, cur, pmDays, end, FACILITY_NAMES)),
    hq_table: hq,
    trend_13m: trend,
    settlement_change: {
      facility_basis: C.prev_month.common_facility_ids ? "common" : "all",
      facility_ids: scIds,
      rows,
      ratios,
      relation_text: r0.settlement.value == null
        ? "전월 자료가 없어 산출 관계를 적지 않았습니다."
        : `추정 정산액 비 ${ratios.settlement.display} ≈ 발전량 비 ${ratios.generation.display} × 추정 정산단가 비 ${ratios.unit_price.display} (당월 ÷ 전월). 세 지표의 산술 관계이며, 원인별 기여율이 아닙니다.`,
      footnote: "추정 정산단가 = Σ(일별 발전량 × 일별 SMP 주간평균) ÷ Σ(일별 발전량)이며, 분자와 분모는 같은 행을 씁니다. 월 정산액을 \"월 발전량 × 월 평균 SMP\"로 계산하지 않습니다. 추정 정산액(주간 SMP 기준 근사)은 실제 정산(시간별 발전량 × 시간별 가격, 기타 요금)과 다른 근사치입니다.",
    },
    smp: {
      label: "SMP 주간평균(06~18시) · 월평균(날짜별 단순평균)",
      current: num(smpOf(cur), "원/kWh", 2),
      compare: [{ to: "prev_month", value: C.prev_month.available ? num(smpOf(days(pm, C.prev_month.end, ids)), "원/kWh", 2) : none("원/kWh", NA, C.prev_month.reason) }],
    },
    checks: {
      note: "각 항목은 서로 겹칠 수 있어 합산하지 않습니다.",
      alerts: { by_level: lv, items: ev.items },
      missing_rows: { facility_days: ev.missing.length, items: ev.missing },
      zero_records: { facility_days: ev.zeros.length, items: ev.zeros },
      low_days: [],
      low_efficiency: { status: "not_applied", label: "효율 저하일 탐지(원인 미확인): 미적용 · 기능 적용 전", facility_days: null },
      capacity_changes: { count: 0, items: [] },
    },
    limits: { caveats: codes.map((code) => ({ code, text: CAVEAT[code] })), fixed: FIXED_LIMITS, partial_weather_days: [] },
    footnotes: ["일평균 발전량은 날짜별 설비 합계의 평균이며, 누락 영향을 보정한 값이 아닙니다.", "표시값 반올림으로 합계와 다를 수 있습니다."],
    sources: {
      files: [
        { file: "01_보령태양광_발전량_일별.csv", use: "발전량·용량·이용률(단위 보정 완료)" },
        { file: "03_SMP_육지_일별집계_시간별포함.csv", use: "SMP 주간평균(06~18시)" },
        { file: "04_통합_설비일별_발전x기상xSMP.csv", use: "추정정산액 행별 대조" },
      ],
      attribution: ATTRIBUTION,
    },
    verification: verificationOf(),
    review_box: { print_only: true, title: "경영진 확인·결정 요청(인쇄용 · 담당자 기입 · 앱에 저장하지 않음)" },
  };
}
