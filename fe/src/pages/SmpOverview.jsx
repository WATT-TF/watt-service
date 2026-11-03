import { Info } from "lucide-react";
import { useState } from "react";
import { useOutletContext, useSearchParams } from "react-router-dom";

import { IS_MOCK } from "../api/queries.js";
import { fetchSmpOverview } from "../api/smp.js";
import PeriodPicker from "../components/PeriodPicker.jsx";
import SmpChart from "../components/SmpChart.jsx";
import SmpTrendChart from "../components/SmpTrendChart.jsx";
import { periodLabel } from "../lib/dataDates.js";
import { DATA_MIN } from "../lib/facilities.js";
import { useLoad } from "../lib/hooks.js";
import { DEFAULT_KIND, SMP_KINDS, YOY_REASONS, fmtPct, fmtSmp, fmtWon, isKind, kindLabel, trendClass } from "../lib/smp.js";

// SMPV SMP 현황(화면 명세 S1). 숫자는 be GET /api/smp/overview 응답 그대로이고 화면은 표시 반올림만 한다.
// 육지 SMP만 있다(제주 선택 없음). 기간을 고르지 않으면 be 가 최근 완료월로 정하고(기간 선택기 빠른 선택과 같다), 응답의 실제 기간을 보인다.
// 추정 정산액은 SMP 종류와 관계없이 주간평균 SMP 기준이라 근거 문구(settlement_basis)를 옆에 고정한다.
export default function SmpOverview() {
  const basis = useOutletContext();
  const [params, setParams] = useSearchParams();
  const kind = isKind(params.get("kind")) ? params.get("kind") : DEFAULT_KIND;
  const start = params.get("start") ?? "";
  const end = params.get("end") ?? "";
  const [rank, setRank] = useState("high");

  const key = basis.loaded ? `${basis.publicUntil}|${kind}|${start}|${end}` : null;
  const res = useLoad(() => fetchSmpOverview({ smpKind: kind, start, end, publicUntil: basis.publicUntil }), key);
  const set = (patch) => setParams(Object.fromEntries(Object.entries({ kind, start, end, ...patch }).filter(([, v]) => v && v !== DEFAULT_KIND)));
  const d = res.data;
  const period = d ? { start: d.request.start, end: d.request.end } : start && end ? { start, end } : null;

  return (
    <div className="w-page">
      <header className="w-head">
        <div className="w-head__row"><h1>SMP 현황</h1>{IS_MOCK && <span className="w-badge w-badge--warn">목업 값</span>}</div>
        <p>육지 SMP(계통한계가격) · 제공 03 자료 · 기간을 고르지 않으면 최근 완료월</p>
      </header>

      <section className="w-card">
        <div className="w-toolbar smp-toolbar">
          <div className="w-toolbar__group" role="group" aria-label="SMP 종류">
            <span className="w-toolbar__label">SMP 종류</span>
            {SMP_KINDS.map((k) => (
              <button key={k.key} type="button" className={`h-chip${kind === k.key ? " is-on" : ""}`} aria-pressed={kind === k.key} onClick={() => set({ kind: k.key })}>{k.label}</button>
            ))}
          </div>
          <div className="w-toolbar__group">
            <span className="w-toolbar__label">기간</span>
            {period ? (
              <PeriodPicker key={`${period.start}|${period.end}|${basis.publicUntil}`} value={period} min={DATA_MIN} max={basis.publicUntil}
                onApply={(p) => set({ start: p.start, end: p.end })} />
            ) : <span className="w-stamp">기간 확인 중…</span>}
            {(start || end) && <button type="button" className="h-link" onClick={() => set({ start: "", end: "" })}>최근 완료월로</button>}
          </div>
        </div>
        {res.status === "loading" && <p className="w-loading">불러오는 중…</p>}
        {res.status === "error" && <ErrorNote error={res.error} publicUntil={basis.publicUntil} onRetry={res.reload} />}
        {d?.status === "no_data" && <p className="w-empty">{periodLabel(period)}에는 SMP 자료가 없어요.</p>}
        {d?.summary && <Kpis d={d} />}
      </section>

      {d?.status === "ok" && (
        <>
          <section className="w-card">
            <div className="w-card__title">
              <h2>일별 SMP 추이 <small>{kindLabel(kind)} · {d.unit}</small></h2>
              <span className="smp-legend"><i className="smp-legend__cur" />조회 기간<i className="smp-legend__prev" />전년 같은 기간</span>
            </div>
            <SmpTrendChart daily={d.daily} prevDaily={d.prev_daily} unit={d.unit} label={`${periodLabel(period)} 일별 SMP`} />
          </section>

          <div className="w-grid2">
            <section className="w-card">
              <div className="w-card__title">
                <h2>SMP 상·하위 일자 <small>{kindLabel(kind)}</small></h2>
                <div className="w-seg">
                  {[["high", "최고가 일자"], ["low", "최저가 일자"]].map(([k, t]) => (
                    <button key={k} type="button" className={`h-chip${rank === k ? " is-on" : ""}`} aria-pressed={rank === k} onClick={() => setRank(k)}>{t}</button>
                  ))}
                </div>
              </div>
              <RankTable rows={rank === "high" ? d.top5 : d.bottom5} unit={d.unit} />
            </section>
            <section className="w-card">
              <div className="w-card__title"><h2>시간대별 SMP 패턴 <small>정산시간별 기간 평균 · {d.unit}</small></h2></div>
              <SmpChart hourly={d.hourly.map((h) => ({ hour: h.hour, value: h.mean }))} detailed label="정산시간별 평균 SMP" />
              <p className="h-muted">시간별 SMP 열의 평균이라 SMP 종류와 관계없어요. 시간은 정산시간(19시 = 18:00~19:00)입니다.</p>
            </section>
          </div>

          <div className="w-grid2">
            <Settlement s={d.settlement} />
            <section className="w-card">
              <div className="w-card__title"><h2>월별 비교 <small>{kindLabel(kind)} · {d.unit}</small></h2></div>
              <MonthTable rows={d.monthly} />
            </section>
          </div>

          <p className="w-stamp">
            출처: 03 SMP 육지 일별집계({d.request.column}) · {d.source.mode === "replay" ? `리플레이 세대 ${d.source.replay_generation}` : "일반 경로"} · 자료 기준 {d.source.public_until}까지
          </p>
        </>
      )}
    </div>
  );
}

function Kpis({ d }) {
  const { summary: s, yoy } = d;
  return (
    <dl className="w-stats smp-kpis">
      <div><dt>기간 평균</dt><dd>{fmtSmp(s.mean)}<small>{d.unit}</small></dd><em>{s.observed_days}일{s.missing_days ? ` · 빈 날 ${s.missing_days}일 제외` : ""}</em></div>
      <div><dt>최고일</dt><dd>{fmtSmp(s.high.value)}<small>{d.unit}</small></dd><em>{s.high.date}{s.high.tie ? " 외 같은 값 있음" : ""}</em></div>
      <div><dt>최저일</dt><dd>{fmtSmp(s.low.value)}<small>{d.unit}</small></dd><em>{s.low.date}{s.low.tie ? " 외 같은 값 있음" : ""}</em></div>
      <div>
        <dt>전년 같은 기간 대비</dt>
        <dd className={trendClass(yoy.change_pct)}>{fmtPct(yoy.change_pct)}</dd>
        <em>{yoy.status === "ok" ? `전년 평균 ${fmtSmp(yoy.mean)} (${yoy.start} ~ ${yoy.end})` : YOY_REASONS[yoy.reason] ?? "비교하지 않았어요"}</em>
      </div>
    </dl>
  );
}

function RankTable({ rows, unit }) {
  return (
    <div className="w-table" role="table" aria-label="SMP 상·하위 일자">
      <div className="w-row w-row--head smp-rank-cols" role="row"><span>순위</span><span>일자</span><span className="w-num">SMP ({unit})</span></div>
      {rows.map((r) => (
        <div key={r.date} className="w-row smp-rank-cols" role="row"><span>{r.rank}</span><span>{r.date}</span><strong className="w-num">{fmtSmp(r.value)}</strong></div>
      ))}
    </div>
  );
}

function MonthTable({ rows }) {
  return (
    <div className="w-table" role="table" aria-label="월별 비교">
      <div className="w-row w-row--head smp-month-cols" role="row"><span>월</span><span className="w-num">평균</span><span className="w-num">최고</span><span className="w-num">최저</span><span className="w-num">전월 대비</span></div>
      {[...rows].reverse().map((m) => (
        <div key={m.month} className="w-row smp-month-cols" role="row">
          <span>{m.month}<small className="h-muted"> {m.observed_days}일</small></span>
          <span className="w-num">{fmtSmp(m.mean)}</span><span className="w-num">{fmtSmp(m.max)}</span><span className="w-num">{fmtSmp(m.min)}</span>
          <span className={`w-num ${trendClass(m.change_pct)}`}>{fmtPct(m.change_pct)}</span>
        </div>
      ))}
      <p className="h-muted">기간 양끝 달은 기간 안의 날만 셉니다. 전월 대비는 두 달이 모두 기간 안에 다 들어올 때만 보입니다.</p>
    </div>
  );
}

function Settlement({ s }) {
  return (
    <section className="w-card">
      <div className="w-card__title"><h2>추정 정산액</h2><span className="w-badge w-badge--warn">참고용 추정</span></div>
      <p className="smp-won">{fmtWon(s.total_won)}<small>원</small></p>
      <p className="h-muted">{s.settlement_basis.label} · 대상 {s.facility_ids ? s.facility_ids.join(", ") : "전체 설비"} · {s.observed_days}일</p>
      {(s.smp_missing_days > 0 || s.blank_generation_rows > 0) && (
        <p className="h-muted">
          {s.smp_missing_days > 0 && `SMP가 없어 뺀 날 ${s.smp_missing_days}일 `}
          {s.blank_generation_rows > 0 && `발전량이 빈 행 ${s.blank_generation_rows}건(0으로 치지 않음)`}
        </p>
      )}
      <p className="w-info"><Info size={16} aria-hidden="true" /> 실제 정산액이 아니라 제공 발전량과 SMP로 낸 참고용 추정치입니다. SMP 종류를 바꿔도 바뀌지 않아요.</p>
    </section>
  );
}

// 422 는 조건 문제라 다시 불러와도 같다: 코드별 안내만 보이고 다시 불러오기는 두지 않는다.
function errorText(error, publicUntil) {
  if (error?.code === "not_implemented") return "SMP 현황 API 준비 중이에요.";
  if (error?.code === "out_of_range") return `조회할 수 있는 기간은 ${DATA_MIN} ~ ${publicUntil}이에요. 기간을 다시 골라 주세요.`;
  if (error?.code === "bad_period") return "시작일이 종료일보다 늦어요. 기간을 다시 골라 주세요.";
  if (error?.code === "unknown_facility") return "공개 자료에 없는 설비가 들어 있어요.";
  if (error?.status === 422) return "조회 조건을 확인해 주세요.";
  return "SMP 현황을 불러오지 못했어요.";
}

function ErrorNote({ error, publicUntil, onRetry }) {
  const retry = error?.code !== "not_implemented" && error?.status !== 422;
  return (
    <p className="w-info w-info--warn" role="alert">
      <Info size={16} aria-hidden="true" /> {errorText(error, publicUntil)} {retry && <button type="button" className="h-link" onClick={onRetry}>다시 불러오기</button>}
    </p>
  );
}
