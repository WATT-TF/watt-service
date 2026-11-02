// 주간 운영보고서 목업 본문(계약 v1.0, BE 전달 자료 contract/report_body.schema.json 과 같은 모양).
// 숫자는 모두 가짜 값이다. 하루 값은 mockDays.js(같은 날이면 같은 값)에서 받는다.
import { addDays } from "../lib/dataDates.js";
import { DATA_MIN, FACILITY_NAMES } from "../lib/facilities.js";
import {
  ATTRIBUTION, CAVEAT, FIXED_LIMITS, basisOf, cfOf, change, dayLabel, days, dot, eventsOf, facilityRow, fmt, genOf,
  none, num, recorded, smpOf, sum, verificationOf, weather, weekdayOf, wonOf,
} from "./mockDays.js";

const dayMwh = (d) => sum(recorded(d).map((c) => c.mwh));

export function weeklyBody({ start, ids, picked, sections, basis, isAuto, generatedAt }) {
  const end = addDays(start, 6);
  const prevStart = addDays(start, -7);
  const prevOk = prevStart >= DATA_MIN;
  const reason = `전주 일부가 제공 데이터 기간(${DATA_MIN}~) 밖이라 전주와 비교하지 않았습니다`;
  const cur = days(start, end, ids);
  const prev = prevOk ? days(prevStart, addDays(start, -1), ids) : null;
  const wx = cur.map((d) => weather(d.date));

  const gen = genOf(cur);
  const prevGen = prev ? genOf(prev) : null;
  const cf = cfOf(cur);
  const prevCf = prev ? cfOf(prev) : null;
  const settle = Math.round(wonOf(cur));
  const prevSettle = prev ? Math.round(wonOf(prev)) : null;
  const ev = eventsOf(cur, ids, start, end);
  const lows = [...cur].sort((a, b) => dayMwh(a) - dayMwh(b)).slice(0, 3);
  const lv = ev.byLevel;
  const kcmp = (curN, prevN, d, unit, chUnit = "%", basisKind = "total") => ({
    to: "prev_week", basis: basisKind, facility_basis: "all", current: num(curN, unit, d),
    value: prevN == null ? none(unit, "비교 불가", reason) : num(prevN, unit, d),
    change: prevN == null ? none(chUnit, "비교 불가", reason) : change(curN, prevN, chUnit),
  });
  const codes = [
    start <= "2025-06-30" && end >= "2025-01-01" && "UNIT_CORRECTED_2025H1",
    wx.some((w) => w.irradiance.status === "before_observation") && "NO_IRRADIANCE_BEFORE_2024_03",
    wx.some((w) => w.irradiance.status === "not_provided") && "NO_WEATHER_2026",
    "ESTIMATED_SETTLEMENT",
    "CAPACITY_FACTOR_SIMPLE",
    (ev.missing.length || ev.zeros.length) && "ZERO_OR_MISSING_DAYS",
  ].filter(Boolean);

  const dir = (c) => (c.value > 0 ? "증가" : "감소");
  const genCh = prev ? change(gen, prevGen) : null;
  const setCh = prev ? change(settle, prevSettle) : null;
  const firstReq = ev.items.find((a) => a.level === "확인 요청");
  const range = `${dot(start)}~${dot(end).slice(5)}`;

  return {
    schema_version: "1.0",
    kind: "weekly",
    title: `보령·신보령 태양광 주간 운영보고서 — ${dayLabel(start)}~${dayLabel(end).slice(5)} [목업 · 가짜 값]`,
    period: { start, end, days: 7 },
    comparisons: [{ key: "prev_week", label: "전주", start: prevStart, end: addDays(start, -1), days: 7, available: prevOk, reason: prevOk ? null : reason, common_facility_ids: null }],
    facilities: { rule: "first_record_on_or_before_end", ids, count: ids.length, label: picked ? `${ids.length}기(선택)` : `${ids.length}기(종료일까지 기록 확인)` },
    sections: { included: sections, excluded: ["daily", "facility"].filter((s) => !sections.includes(s)), always: ["summary", "header_basis", "checks", "basis_detail", "limits", "sources"] },
    basis: basisOf(basis, generatedAt),
    summary_sentences: [
      prev ? `이번 주(${range}) 발전량은 ${fmt(gen, 3)} MWh로 전주보다 ${fmt(genCh.value, 2)}% ${dir(genCh)}했습니다.`
        : `이번 주(${range}) 발전량은 ${fmt(gen, 3)} MWh이며, 전주 일부가 제공 데이터 기간 밖이라 전주와 비교하지 않았습니다.`,
      prev ? `추정 정산액(주간 SMP 기준 근사)은 ${fmt(settle, 0)}원으로 전주보다 ${fmt(setCh.value, 2)}% ${dir(setCh)}했습니다.`
        : `추정 정산액(주간 SMP 기준 근사)은 ${fmt(settle, 0)}원입니다.`,
      firstReq ? `확인 요청 ${lv["확인 요청"]}건(${firstReq.facility_id} ${dot(firstReq.start)} ${firstReq.type_label}${lv["확인 요청"] > 1 ? " 등" : ""})이 있으며, 원인은 제공 데이터로 확인할 수 없습니다.`
        : "확인 요청 알림은 없습니다.",
    ],
    kpis: [
      { key: "generation", label: "주간 발전량", label_note: null, value: num(gen, "MWh", 3), compare: [kcmp(gen, prevGen, 3, "MWh")] },
      { key: "daily_mean_generation", label: "일평균 발전량", label_note: "날짜별 설비 합계의 평균", value: num(gen / 7, "MWh", 3), compare: [kcmp(gen / 7, prev ? prevGen / 7 : null, 3, "MWh", "%", "daily_mean")] },
      { key: "capacity_factor", label: "평균 이용률", label_note: "설비-일 단순평균", value: num(cf, "%", 2), compare: [kcmp(cf, prevCf, 2, "%", "%p")] },
      { key: "settlement", label: "추정 정산액", label_note: "주간 SMP 기준 근사", value: num(settle, "원", 0), compare: [kcmp(settle, prevSettle, 0, "원")] },
      { key: "alerts", label: "확인 요청", label_note: "정보 알림은 따로 셈", value: num(lv["확인 요청"], "건", 0), secondary: { label: "정보", value: num(lv["정보"], "건", 0) }, compare: [] },
      { key: "missing_rows", label: "행 누락", label_note: "0 기록과 구분", value: num(ev.missing.length, "설비·일", 0), compare: [] },
    ],
    daily: cur.map((d, i) => ({
      date: d.date,
      weekday: weekdayOf(d.date),
      generation: num(dayMwh(d), "MWh", 3),
      prev_same_weekday: prev ? num(dayMwh(prev[i]), "MWh", 3) : none("MWh", "비교 불가", "비교 날짜가 제공 데이터 기간 밖"),
      facilities_recorded: recorded(d).length,
      facilities_expected: d.expected,
      ...wx[i],
      flags: [
        ...(d.cells.some((c) => c.missing) ? ["missing_row"] : []),
        ...(d.cells.some((c) => c.zero) ? ["zero_record"] : []),
        ...(lows.includes(d) ? ["low_rank"] : []),
      ],
    })),
    facility_table: ids.map((id) => facilityRow(id, cur, prev, end, FACILITY_NAMES)),
    hq_table: null,
    trend_13m: null,
    settlement_change: null,
    smp: {
      label: "SMP 주간평균(06~18시) · 주 평균(날짜별 단순평균)",
      current: num(smpOf(cur), "원/kWh", 2),
      compare: [{ to: "prev_week", value: prev ? num(smpOf(prev), "원/kWh", 2) : none("원/kWh", "비교 불가", reason) }],
    },
    checks: {
      note: "각 항목은 서로 겹칠 수 있어 합산하지 않습니다.",
      alerts: { by_level: lv, items: ev.items },
      missing_rows: { facility_days: ev.missing.length, items: ev.missing },
      zero_records: { facility_days: ev.zeros.length, items: ev.zeros },
      low_days: lows.map((d, i) => ({ date: d.date, rank: i + 1, generation: num(dayMwh(d), "MWh", 3) })),
      low_efficiency: { status: "not_applied", label: "효율 저하일 탐지(원인 미확인): 미적용 · 기능 적용 전", facility_days: null },
      capacity_changes: { count: 0, items: [] },
    },
    limits: {
      caveats: codes.map((code) => ({ code, text: CAVEAT[code] })),
      fixed: [...FIXED_LIMITS, "기상은 보령 ASOS 관측소 값이며 현장 측정값이 아닙니다."],
      partial_weather_days: [],
    },
    footnotes: ["발전량이 낮은 일자는 전체 설비 합계 기준 하위 3일이며, 이상 판정이 아닙니다.", "표시값 반올림으로 합계와 다를 수 있습니다."],
    sources: {
      files: [
        { file: "01_보령태양광_발전량_일별.csv", use: "발전량·용량·이용률(단위 보정 완료)" },
        { file: "02_보령ASOS_일별집계.csv", use: "일사·강수(보령 관측소)" },
        { file: "03_SMP_육지_일별집계_시간별포함.csv", use: "SMP 주간평균(06~18시)" },
        { file: "04_통합_설비일별_발전x기상xSMP.csv", use: "추정정산액 행별 대조" },
      ],
      attribution: ATTRIBUTION,
    },
    verification: verificationOf(),
    review_box: { print_only: true, title: "회의 후 확인 사항(인쇄용 · 앱에 저장하지 않음)" },
  };
}
