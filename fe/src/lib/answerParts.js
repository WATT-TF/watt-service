// 질문과 근거 화면 조각(표시용). 값은 06 응답 그대로 쓰고 새 숫자를 만들지 않는다.
// 설비·기간은 figures 의 구조 칸(facility_id·period_start·period_end)만 읽는다(질문 문장·이름으로 판단하지 않음).

const SOURCE_NAME = { "00": "설비 마스터", "01": "일별 발전량", "02": "보령 ASOS 기상", "03": "육지 SMP", "04": "통합 설비일별" };

// "03_SMP_육지_…csv" → "제공 03 · 육지 SMP". 모르는 파일은 이름 그대로
export function sourceLabel(file = "") {
  const no = file.slice(0, 2);
  return SOURCE_NAME[no] ? `제공 ${no} · ${SOURCE_NAME[no]}` : file;
}

// figures 를 기간별로 묶는다: [{ start, end, names }]. 같은 기간의 수치 이름을 모은다
export function figurePeriods(figures = []) {
  const groups = new Map();
  for (const f of figures) {
    if (!f.period_start) continue;
    const end = f.period_end ?? f.period_start;
    const key = `${f.period_start}~${end}`;
    if (!groups.has(key)) groups.set(key, { start: f.period_start, end, names: [] });
    if (!groups.get(key).names.includes(f.name)) groups.get(key).names.push(f.name);
  }
  return [...groups.values()];
}

// 응답 수치에 나온 설비(여러 설비 합 ALL·빈 칸 제외), 처음 나온 순서
export const figureFacilities = (figures = []) => [...new Set(figures.map((f) => f.facility_id).filter((id) => id && id !== "ALL"))];

const numeric = (f) => typeof f.value === "number" && Number.isFinite(f.value);

// 결과 상세: 설비별 수치가 2개 이상(같은 단위)이면 그것을 같은 축 막대로, 아니면 수가 가장 많은 단위의 수치들을 막대로.
// 막대가 될 수치가 1개뿐이거나 음수가 섞이면 막대 없이 값으로 보인다.
// headlines = 막대 밖에서 값으로 크게 보일 수치(막대가 있으면 같은 단위의 합계 등 1개, 없으면 앞에서부터 최대 3개)
export function resultView(figures = [], maxBars = 8) {
  const nums = figures.filter(numeric);
  const perFacility = nums.filter((f) => f.facility_id && f.facility_id !== "ALL");
  const sameUnit = (list) => list.length > 0 && list.every((f) => f.unit === list[0].unit);
  let bars = [];
  if (perFacility.length >= 2 && sameUnit(perFacility)) bars = perFacility;
  else {
    const byUnit = new Map();
    for (const f of nums) byUnit.set(f.unit, [...(byUnit.get(f.unit) ?? []), f]);
    const biggest = [...byUnit.values()].sort((a, b) => b.length - a.length)[0] ?? [];
    if (biggest.length >= 2) bars = biggest;
  }
  if (bars.some((f) => f.value < 0) || bars.length > maxBars) bars = [];
  const headlines = bars.length
    ? nums.filter((f) => !bars.includes(f) && f.unit === bars[0].unit).slice(0, 1)
    : nums.slice(0, 3);
  return { bars, headlines };
}

const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const DAY_UNIT = "일";

// 답 문장에서 figures 값과 글자가 같은 부분만 강조한다. 값의 소수 0~3자리 표기(쉼표 포함) + 바로 뒤 단위를 함께 찾는다(단위 있는 수치).
// 한 글자 숫자는 강조하지 않는다("6기" 같은 말에 걸리지 않게). 결과: [{ text, hit }]
// 답 요약을 화면에서 나눠 보인다(글자는 바꾸거나 빼지 않음): 결과 문장 + "라벨: 내용" 줄들.
// ai 요약은 결과 문장 · 기준 절("; "로 잇고 끝 ".") · "데이터 한계: …." 를 공백으로 잇는다(watt_ai/core/summary.py).
// 문장 끝(". ")·절 끝("; ") 바로 뒤의 "라벨: " 부터를 기준 줄로 본다. 라벨이 없는 절은 라벨 없이 이어 보인다.
const LABEL = /^([가-힣·][가-힣·\s]{0,18}): ([\s\S]*)$/;
export function splitAnswer(text = "") {
  const first = text.search(/(?:^|(?<=[.;]) )[가-힣·][가-힣·\s]{0,18}: /);
  if (first < 0) return { main: text, items: [] };
  const main = text.slice(0, first).trim();
  const items = text.slice(first).trim().split(/(?<=[.;])\s+/).map((part) => {
    const t = part.replace(/;$/, "");
    const m = t.match(LABEL);
    return m ? { label: m[1], body: m[2] } : { label: null, body: t };
  });
  return { main, items };
}

export function highlightParts(text = "", figures = []) {
  const alts = [];
  for (const f of figures.filter(numeric)) {
    // 단위가 있는 수치는 단위까지 붙은 곳만 찾는다(ai 요약은 값마다 단위를 붙인다).
    // 단위 없이 찾으면 "9월 10일"의 10이 일사량 10.26 MJ/m2의 소수 0자리 표기 "10"에 걸린다.
    const unit = f.unit ? `\\s?${escape(f.unit)}` : "";
    // 날 수(단위 "일") "30일"은 날짜 "11월 30일"과 글자가 같아 "월" 바로 뒤에서는 찾지 않는다
    const notDate = f.unit === DAY_UNIT ? "(?<!월\\s?)" : "";
    // 반올림 경계 값(4.35)은 ai 표기(파이썬 round → 4.3)와 브라우저 표기(4.4)가 다를 수 있어 양쪽을 다 찾는다
    for (const v of [f.value * (1 - 1e-12), f.value * (1 + 1e-12)]) {
      for (let d = 0; d <= 3; d += 1) {
        const num = v.toLocaleString("ko-KR", { minimumFractionDigits: d, maximumFractionDigits: d });
        if (num.replace(/\D/g, "").length >= 2) alts.push(`${notDate}${escape(num)}${unit}`);
      }
    }
  }
  if (!alts.length) return [{ text, hit: false }];
  const re = new RegExp(`(?<![\\d.,])(?:${[...new Set(alts)].sort((a, b) => b.length - a.length).join("|")})(?![\\d]|[.,]\\d)`, "g");
  const parts = [];
  let last = 0;
  for (const m of text.matchAll(re)) {
    if (m.index > last) parts.push({ text: text.slice(last, m.index), hit: false });
    parts.push({ text: m[0], hit: true });
    last = m.index + m[0].length;
  }
  if (last < text.length) parts.push({ text: text.slice(last), hit: false });
  return parts;
}

// 이어서 질문할 때 넘길 조건 후보: 설비 = 응답 수치의 설비, 기간 후보 = 응답 수치의 기간(하나뿐이면 미리 고른다)
export function carryFrom(figures = []) {
  const periods = figurePeriods(figures);
  return {
    units: figureFacilities(figures),
    periods,
    period: periods.length === 1 ? { start: periods[0].start, end: periods[0].end } : null,
  };
}
