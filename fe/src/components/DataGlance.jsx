import { CalendarDays, Cloud, CloudRain, CloudSun, Droplets, RotateCw, Sun, SunMedium, Thermometer } from "lucide-react";

import { settleHoursShort } from "../lib/dataDates.js";
import SmpSpark from "./SmpSpark.jsx";
import SolarMotion from "./SolarMotion.jsx";

const fmt = (v, d = 2) => (typeof v === "number" ? v.toLocaleString("ko-KR", { minimumFractionDigits: d, maximumFractionDigits: d }) : "—");
// be 사유 코드 → 화면 글자(home_summary.py: 카드 no_row·NO_WEATHER_2026, 칸 before_observation·missing)
const NO_DATA_REASON = { NO_WEATHER_2026: "2026년 기상 자료 미제공", no_row: "해당일 자료 행 없음", before_observation: "관측 전", missing: "결측" };

// 자료 한눈에 보기(MAIN v4): 전일(= 자료 기준일의 전날 = 공개 상한) SMP·기상 카드 두 장. 숫자는 응답 그대로, 화면은 계산하지 않는다.
// "현재·오늘·실시간"이라는 말을 쓰지 않는다(용어집: 예보·실시간 자료 없음). 오르내림에 빨강·초록을 쓰지 않는다.
export default function DataGlance({ date, asOfDate, summary, mock, onRetry, onOpenSmp, onAskWeather }) {
  return (
    <section className="v4-glance" aria-labelledby="glance-title">
      <div className="v4-glance__head">
        <h2 id="glance-title">자료 한눈에 보기</h2>
        <span className="v4-date-pill"><CalendarDays size={11} strokeWidth={2.5} aria-hidden="true" />{date}</span>
        <span className="v4-ink-3 v4-fs-12">자료 기준일의 전일</span>
        {mock && <span className="v4-badge-mock v4-ml-auto" title="VITE_USE_MOCK: 화면 확인용 가짜 값">목업 값</span>}
        <SolarMotion inline />
      </div>
      <div className="v4-glance__grid">
        <Body summary={summary} onRetry={onRetry} onOpenSmp={onOpenSmp} onAskWeather={onAskWeather} />
      </div>
      <p className="v4-glance__note">전일은 서비스 자료 기준일{asOfDate ? `(${asOfDate})` : ""}의 전날입니다.</p>
    </section>
  );
}

function Body({ summary, onRetry, onOpenSmp, onAskWeather }) {
  if (summary.status === "loading") return <><Skeleton tall /><Skeleton /></>;
  if (summary.status === "error") {
    const notReady = summary.error?.code === "not_implemented";
    return (
      <div className="v4-card v4-card--wide" role="status">
        <strong>{notReady ? "홈 요약 API가 아직 준비되지 않았어요" : "자료를 불러오지 못했어요"}</strong>
        <span className="v4-ink-3 v4-fs-12">{notReady ? "be 작업 뒤 연결됩니다. 숫자를 대신 채우지 않고 비워 둡니다." : "잠시 뒤 다시 시도해 주세요."}</span>
        {!notReady && <button type="button" className="v4-retry" onClick={onRetry}><RotateCw size={14} aria-hidden="true" /> 다시 시도</button>}
      </div>
    );
  }
  const { smp, weather } = summary.data ?? {};
  return (
    <>
      <SmpCard smp={smp} onOpen={onOpenSmp} />
      <WeatherCard weather={weather} onAsk={onAskWeather} />
    </>
  );
}

function Skeleton({ tall = false }) {
  return (
    <div className="v4-card" aria-busy="true" aria-label="자료를 불러오는 중">
      <div className="v4-skel" style={{ width: 120, height: 18 }} />
      <div className="v4-skel" style={{ width: 180, height: 34 }} />
      <div className="v4-skel" style={{ height: tall ? 150 : 110 }} />
    </div>
  );
}

function SmpCard({ smp, onOpen }) {
  if (!smp || smp.status !== "ok") {
    return (
      <article className="v4-card v4-card--col">
        <div className="v4-card__head"><span className="v4-card__title">전일 SMP</span>{smp?.date && <span className="v4-mono-meta">{smp.date}</span>}</div>
        <div className="v4-wx-empty">
          <span className="v4-tag-caution">자료 없음</span>
          <div className="v4-wx-empty__title">해당일 SMP 자료가 없습니다</div>
        </div>
      </article>
    );
  }
  const diff = smp.prev?.diff;
  const column = smp.weekday_avg?.column ?? "";
  return (
    <article className="v4-card v4-card--link" onClick={onOpen}>
      <div className="v4-card__head">
        <span className="v4-card__title">전일 SMP</span>
        <span className="v4-mono-meta">{smp.date}</span>
        <span className="v4-tag-primary v4-ml-auto" title="정산시간 07~18시 = 06:00~18:00">{smp.region} · 주간평균 07~18시</span>
        <span className="v4-ink-4" aria-hidden="true">›</span>
      </div>
      <div className="v4-kpi">
        <span className="v4-kpi__value">{fmt(smp.weekday_avg?.value)}</span>
        <span className="v4-kpi__unit">{smp.unit}</span>
        {typeof diff === "number" && (
          <span className="v4-kpi__delta" title={`${smp.prev.date} 주간평균 대비`}>
            {diff > 0 ? "▲" : diff < 0 ? "▼" : "−"} {fmt(Math.abs(diff))} <span>전일 대비</span>
          </span>
        )}
      </div>
      <div className="v4-mini-stats">
        <MiniStat label="일가중평균 KPX" value={fmt(smp.kpx_weighted?.value)} />
        <MiniStat label={`최고 · ${settleHoursShort(smp.max?.hours)}`} value={fmt(smp.max?.value)} primary />
        <MiniStat label={`최저 · ${settleHoursShort(smp.min?.hours)}`} value={fmt(smp.min?.value)} />
      </div>
      <SmpSpark hourly={smp.hourly} max={smp.max} label={`${smp.date} 시간별 SMP 선 그래프`} />
      <div className="v4-card__foot">
        <span className="v4-fs-11 v4-ink-3">주간평균 · 원자료 <span className="v4-mono v4-ink-2">{column.split("_").pop()}</span> 열</span>
        <button type="button" className="v4-link-primary v4-ml-auto" onClick={(e) => { e.stopPropagation(); onOpen(); }}>상세 보기 ↗</button>
      </div>
    </article>
  );
}

function MiniStat({ label, value, primary = false }) {
  return (
    <div className="v4-mini-stat">
      <div className="v4-mini-stat__label">{label}</div>
      <div className={`v4-mini-stat__value${primary ? " v4-is-primary" : ""}`}>{value}</div>
    </div>
  );
}

// 기상 값 칸: 값이 없으면 이유(관측 전·결측)를 글자로 보인다
function wx(field, d, unit) {
  if (typeof field?.value !== "number") return <span className="v4-missing">{NO_DATA_REASON[field?.reason] ?? "결측"}</span>;
  return <>{fmt(field.value, d)}{unit && <> <small>{unit}</small></>}</>;
}

// 카드 그림: 강수·일조 값으로만 고른다(날씨를 판정하지 않음, 글자 없이 그림만). 값이 없으면 온도계.
// 강수 0.1mm 이상 → 비 / 일조 6시간 이상 → 해 / 2시간 이상 → 해·구름 / 그 밖 → 구름
function WxIcon({ f }) {
  const rain = f.rain_mm?.value, sun = f.sunshine_hr?.value;
  const [Icon, tone] = typeof rain === "number" && rain >= 0.1 ? [CloudRain, "rain"]
    : typeof sun !== "number" ? [Thermometer, "plain"]
    : sun >= 6 ? [Sun, "sun"] : sun >= 2 ? [CloudSun, "sun"] : [Cloud, "cloud"];
  return <span className={`v4-wx-icon v4-wx-icon--${tone}`} title="강수량·일조 값으로 고른 그림" aria-hidden="true"><Icon size={24} /></span>;
}

// 최저~최고 기온 막대와 평균 위치. 셋 중 하나라도 없으면 그리지 않는다(채우지 않음)
function TempRange({ f }) {
  const lo = f.min_temp_c?.value, hi = f.max_temp_c?.value, avg = f.avg_temp_c?.value;
  if (![lo, hi, avg].every((v) => typeof v === "number") || hi < lo) return null;
  const at = hi === lo ? 50 : Math.min(100, Math.max(0, ((avg - lo) / (hi - lo)) * 100));
  return (
    <div className="v4-wx-range" aria-label={`최저 ${fmt(lo, 1)}°C, 최고 ${fmt(hi, 1)}°C`}>
      <span className="v4-wx-range__end">최저 <b>{fmt(lo, 1)}°</b></span>
      <span className="v4-wx-range__bar"><i style={{ left: `${at}%` }} title={`일평균 ${fmt(avg, 1)}°C`} /></span>
      <span className="v4-wx-range__end">최고 <b>{fmt(hi, 1)}°</b></span>
    </div>
  );
}

function WeatherCard({ weather, onAsk }) {
  const ok = weather?.status === "ok";
  const f = weather?.fields ?? {};
  // 2026년(제공 02 없음)은 기상청 API 보완값일 수 있다(DEC-20261103-01). 그때는 출처를 머리 칩과 아래 줄로 밝힌다
  const sup = ok ? weather?.supplement : null;
  return (
    <article className="v4-card v4-card--col">
      <div className="v4-card__head">
        <span className="v4-card__title">전일 날씨</span>
        {weather?.date && <span className="v4-mono-meta">{weather.date}</span>}
        <span className="v4-tag-neutral v4-ml-auto" title={weather?.station ?? undefined}>보령 ASOS</span>
        {sup && <span className="v4-tag-caution" title={`${sup.source} · ${sup.rule}`}>API 보완</span>}
      </div>
      {!ok ? (
        <div className="v4-wx-empty">
          <span className="v4-tag-caution">자료 없음</span>
          <div className="v4-wx-empty__title">해당일 기상 자료가 없습니다</div>
          <div className="v4-wx-empty__desc">
            {weather?.reason && <>{NO_DATA_REASON[weather.reason] ?? weather.reason}<br /></>}
            {weather?.last_available && <>마지막 제공일 <span className="v4-mono v4-ink">{weather.last_available}</span></>}
          </div>
          {weather?.last_available && <button type="button" className="v4-link-primary" onClick={() => onAsk(weather.last_available)}>제공 기간으로 질문하기 ↗</button>}
        </div>
      ) : (
        <div className="v4-wx-data">
          <div className="v4-wx-data__main">
            <WxIcon f={f} />
            <div>
              <div className="v4-wx-data__temp">{typeof f.avg_temp_c?.value === "number" ? <>{fmt(f.avg_temp_c.value, 1)}<span> °C</span></> : wx(f.avg_temp_c, 1)}</div>
              <div className="v4-fs-12 v4-ink-3" style={{ marginTop: 4 }}>일평균 기온</div>
            </div>
          </div>
          <TempRange f={f} />
          <div className="v4-mini-stats">
            <div className="v4-mini-stat"><div className="v4-mini-stat__label"><Sun size={13} className="v4-wx-sun" aria-hidden="true" />일조</div><div className="v4-mini-stat__value">{wx(f.sunshine_hr, 1, "h")}</div></div>
            <div className="v4-mini-stat"><div className="v4-mini-stat__label"><Droplets size={13} className="v4-wx-rain" aria-hidden="true" />강수</div><div className="v4-mini-stat__value">{wx(f.rain_mm, 1, "mm")}</div></div>
            <div className="v4-mini-stat"><div className="v4-mini-stat__label"><SunMedium size={13} className="v4-wx-sun" aria-hidden="true" />일사</div><div className="v4-mini-stat__value">{wx(f.irradiance_mj, 2)}</div></div>
          </div>
          <div className="v4-wx-data__foot">전일 하루 합계 · 일사 MJ/m²</div>
          {sup && (
            <div className="v4-wx-data__foot v4-wx-data__sup">
              {sup.label} · 질문 답변에는 쓰지 않습니다
              {typeof sup.observed_hours === "number" && sup.observed_hours < 24 && <> · 관측 {sup.observed_hours}시간 기준</>}
            </div>
          )}
        </div>
      )}
    </article>
  );
}
