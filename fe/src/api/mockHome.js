// 홈 목업(설비 목록·홈 요약). 숫자는 모두 가짜 값이다(제공 자료와 무관, 저장소 규칙 5번).
// 모양은 BE 전달 자료(PR #89) docs/guides/운영보고서_BE전달/README.md 9-1과 contract/dashboard_summary_fake.json 을 따른다.
// 목업 서버 역할이라 평균·최고·최저를 여기서 만든다(화면 코드는 계산하지 않는다).
import { FACILITIES } from "../lib/facilities.js";
import { addDays } from "../lib/dataDates.js";

const SHORT_HISTORY_START = { "BR-PV06": "2026-04-01", "BR-PV07": "2026-04-01" };

// be 처럼 공개 상한까지 기록이 있는 설비만 준다(BR-PV06·07은 2026-04-01부터).
export function mockFacilities(publicUntil) {
  return FACILITIES.filter((f) => (SHORT_HISTORY_START[f.id] ?? "2023-11-01") <= publicUntil).map((f) => ({
    id: f.id,
    region: f.id.slice(0, 2),
    capacityKw: null,
    dataStart: SHORT_HISTORY_START[f.id] ?? "2023-11-01",
    dataEnd: publicUntil,
  }));
}

// 날짜마다 같은 가짜 곡선(밤 낮음, 낮 높음)
function fakeHourly(date) {
  const seed = [...date].reduce((a, c) => a + c.charCodeAt(0), 0) % 17;
  return Array.from({ length: 24 }, (_, i) => {
    const hour = i + 1;
    const day = hour >= 9 && hour <= 20 ? 34 : hour >= 7 && hour <= 22 ? 16 : 0;
    return { hour, value: Math.round((96 + seed + day + (hour % 5)) * 100) / 100 };
  });
}

const mean = (xs) => Math.round((xs.reduce((a, b) => a + b, 0) / xs.length) * 100) / 100;

function fakeSmp(date) {
  const hourly = fakeHourly(date);
  const vals = hourly.map((h) => h.value);
  const max = Math.max(...vals);
  const min = Math.min(...vals);
  return {
    hourly,
    weekdayAvg: mean(hourly.filter((h) => h.hour >= 7 && h.hour <= 18).map((h) => h.value)),
    kpx: mean(vals),
    max: { value: max, hours: hourly.filter((h) => h.value === max).map((h) => h.hour) },
    min: { value: min, hours: hourly.filter((h) => h.value === min).map((h) => h.hour) },
  };
}

const MOCK_SUPPLEMENT = {
  id: "kma-asos235-2026-v1",
  label: "기상청 API 보완(제공 데이터 아님)",
  source: "기상청 API허브 ASOS 보령(235) 시간자료",
  rule: "제공 02와 같은 일 집계 규칙",
  observed_hours: 24,
  missing_hours: [],
};

export function mockDashboard(date) {
  const cur = fakeSmp(date);
  const prevDate = addDays(date, -1);
  const prev = date > "2023-11-01" ? fakeSmp(prevDate) : null;
  const source = { mode: "normal", replay_generation: null, load_id: "mock", public_until: date, cap_applied: true };
  const noWeather = date >= "2026-01-01";
  return {
    data_basis: { mode: "normal", as_of_date: addDays(date, 1), public_until: date, replay_generation: null },
    requested_date: date,
    calc_version: "mock",
    smp: {
      status: "ok",
      date,
      region: "육지",
      unit: "원/kWh",
      weekday_avg: { value: cur.weekdayAvg, column: "SMP_주간평균_07to18" },
      kpx_weighted: { value: cur.kpx, column: "SMP_일가중평균_KPX" },
      prev: prev ? { date: prevDate, weekday_avg: prev.weekdayAvg, diff: Math.round((cur.weekdayAvg - prev.weekdayAvg) * 100) / 100 } : null,
      max: cur.max,
      min: cur.min,
      hourly: cur.hourly,
      source,
    },
    // 2026년(02 없음)은 be처럼 기상청 API 보완 카드(DEC-20261103-01). 값은 아래와 같은 가짜 값
    weather: noWeather && date > "2026-08-31"
      ? { status: "no_data", date, station: "보령(235)", last_available: "2025-12-31", reason: "NO_WEATHER_2026", fields: null, supplement: null, source }
      : {
          status: "ok",
          date,
          station: "보령(235)",
          last_available: "2025-12-31",
          reason: null,
          fields: {
            avg_temp_c: { value: 12.3, reason: null },
            max_temp_c: { value: 18.4, reason: null },
            min_temp_c: { value: 7.1, reason: null },
            rain_mm: { value: 0, reason: null },
            sunshine_hr: { value: 8.2, reason: null },
            irradiance_mj: date < "2024-03-07" ? { value: null, reason: "before_observation" } : { value: 16.5, reason: null },
          },
          supplement: noWeather ? MOCK_SUPPLEMENT : null,
          source,
        },
  };
}
