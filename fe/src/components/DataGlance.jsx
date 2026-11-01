import { ArrowUpRight, CalendarDays, RotateCw } from "lucide-react";

import SmpChart from "./SmpChart.jsx";

const fmt = (v, d = 2) => (typeof v === "number" ? v.toLocaleString("ko-KR", { minimumFractionDigits: d, maximumFractionDigits: d }) : "—");
const NO_DATA_REASON = { NO_WEATHER_2026: "2026년 기상 자료 미제공", before_observation: "관측 전" };
const WEATHER_FIELDS = [
  ["avg_temp_c", "평균기온", "°C", 1],
  ["max_temp_c", "최고기온", "°C", 1],
  ["min_temp_c", "최저기온", "°C", 1],
  ["rain_mm", "강수량", "mm", 1],
  ["sunshine_hr", "일조시간", "hr", 1],
  ["irradiance_mj", "일사량", "MJ/㎡", 2],
];

// 자료 한눈에 보기: 전일(= 자료 기준일의 전날 = 공개 상한) SMP·기상. 숫자는 응답 그대로, 화면은 계산하지 않는다.
// "현재·오늘·실시간"이라는 말을 쓰지 않는다(용어집: 예보·실시간 자료 없음).
export default function DataGlance({ date, summary, mock, onRetry, onOpenSmp }) {
  return (
    <section className="h-glance" aria-labelledby="glance-title">
      <div className="h-glance__head">
        <h2 id="glance-title">자료 한눈에 보기</h2>
        <span className="h-datechip"><CalendarDays size={16} aria-hidden="true" /> {date}</span>
        <span className="h-muted">자료 기준일의 전일</span>
        {mock && <span className="h-badge" title="VITE_USE_MOCK: 화면 확인용 가짜 값">목업 값</span>}
      </div>
      <div className="h-card h-glance__card">
        <Body summary={summary} onRetry={onRetry} onOpenSmp={onOpenSmp} />
        <p className="h-glance__note">전일은 서비스 자료 기준일의 전날입니다. SMP 시간은 정산시간(구간이 끝나는 시각)입니다.</p>
      </div>
    </section>
  );
}

function Body({ summary, onRetry, onOpenSmp }) {
  if (summary.status === "loading") return <div className="h-state h-state--wide"><p className="h-muted">자료를 불러오는 중이에요.</p></div>;
  if (summary.status === "error") {
    const notReady = summary.error?.code === "not_implemented";
    return (
      <div className="h-state h-state--wide">
        <p><strong>{notReady ? "홈 요약 API가 아직 준비되지 않았어요" : "자료를 불러오지 못했어요"}</strong></p>
        <p className="h-muted">{notReady ? "be 작업 뒤 연결됩니다. 숫자를 대신 채우지 않고 비워 둡니다." : "잠시 뒤 다시 시도해 주세요."}</p>
        {!notReady && <button type="button" className="h-btn h-btn--ghost" onClick={onRetry}><RotateCw size={16} aria-hidden="true" /> 다시 시도</button>}
      </div>
    );
  }
  const { smp, weather } = summary.data ?? {};
  return (
    <div className="h-glance__grid">
      <SmpPane smp={smp} onOpen={onOpenSmp} />
      <WeatherPane weather={weather} />
    </div>
  );
}

function SmpPane({ smp, onOpen }) {
  if (!smp || smp.status !== "ok") {
    return <div className="h-pane"><p className="h-pane__title">전일 SMP</p><div className="h-state"><p><strong>해당일 SMP 자료 없음</strong></p></div></div>;
  }
  const diff = smp.prev?.diff;
  return (
    <div className="h-pane">
      <p className="h-pane__title">전일 SMP</p>
      <div className="h-kpi">
        <span className="h-kpi__value">{fmt(smp.weekday_avg?.value)}</span>
        <span className="h-kpi__unit">{smp.unit}</span>
        {typeof diff === "number" && (
          <span className="h-kpi__delta">
            {diff > 0 ? "▲" : diff < 0 ? "▼" : "−"} {fmt(Math.abs(diff))}
            <span className="h-muted"> 전날({smp.prev.date.slice(5)}) 대비</span>
          </span>
        )}
      </div>
      <p className="h-subtitle">시간대별 SMP 흐름</p>
      <SmpChart hourly={smp.hourly} label={`${smp.date} 시간별 SMP`} />
      <div className="h-pane__foot">
        <span className="h-muted">주간평균(06:00~18:00) · 03 {smp.weekday_avg?.column}</span>
        <button type="button" className="h-link" onClick={onOpen}>상세 보기 <ArrowUpRight size={16} aria-hidden="true" /></button>
      </div>
    </div>
  );
}

function WeatherPane({ weather }) {
  return (
    <div className="h-pane h-pane--side">
      <p className="h-pane__title">전일 기상 · 보령 ASOS</p>
      {!weather || weather.status !== "ok" ? (
        <div className="h-state">
          <p><strong>해당일 자료 없음</strong></p>
          {weather?.reason && <p className="h-muted">{NO_DATA_REASON[weather.reason] ?? weather.reason}</p>}
          {weather?.last_available && <p className="h-muted">마지막 제공일 {weather.last_available}</p>}
        </div>
      ) : (
        <dl className="h-weather">
          {WEATHER_FIELDS.map(([key, name, unit, d]) => {
            const f = weather.fields?.[key];
            return (
              <div key={key}>
                <dt>{name}</dt>
                <dd>{typeof f?.value === "number" ? <>{fmt(f.value, d)} <small>{unit}</small></> : <span className="h-muted">{NO_DATA_REASON[f?.reason] ?? "결측"}</span>}</dd>
              </div>
            );
          })}
        </dl>
      )}
    </div>
  );
}
