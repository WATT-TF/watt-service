import { ArrowLeft, Bookmark, CircleHelp, Info } from "lucide-react";
import { Fragment, useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";

import { getAlarm, scrapAlarm } from "../api/queries.js";
import AskBox from "../components/AskBox.jsx";
import { LevelChip } from "../components/WChips.jsx";
import { DETECTION_LABEL, HIDDEN_ALARM_TYPES, askText, periodText, typeLabel } from "../lib/alarms.js";
import { formatDateTime } from "../lib/dates.js";
import { FACILITY_NAMES } from "../lib/facilities.js";
import { useLoad } from "../lib/hooks.js";
import { formatDate, formatRaw } from "../lib/labels.js";

const dash = (v, unit = "") => (v == null ? "—" : `${formatRaw(v)}${unit}`);
const countsText = (counts) => Object.entries(counts ?? {}).map(([k, n]) => `${k} ${formatRaw(n)}일`).join(" · ") || "—";
// 제공 01 상태. 어느 상태도 운영 정상 판정이 아니라서 "값 있음"을 녹색으로 칠하지 않는다(ALERT_API.md 7절).
const STATUS_CLS = { "행 없음": "partial", "값 결측": "partial", "0값": "partial", "설비 기간 밖": "", "값 있음": "plain" };
// 비교 함수의 한계 문장(limitations)은 필드 이름(sum_complete 등)이 섞여 있어 같은 뜻을 화면 문장으로 둔다(ALERT_API.md 8절).
const LIMITS = [
  "값은 제공 01 기준이며 API 값은 쓰지 않습니다.",
  "구간 합계는 값이 있는 날(값 있음·0값)만 더하며, 행 없음·값 결측일을 0으로 보지 않습니다.",
  "기간 비교·같은 날 설비 비교는 원인 판정이 아닙니다.",
  "설비 기간 밖은 그 설비의 데이터 대상 기간이 아니라는 뜻이며 누락이 아닙니다.",
];
const StatusChip = ({ status }) => <span className={`w-chip${STATUS_CLS[status] ? ` w-chip--${STATUS_CLS[status]}` : ""}`}>{status ?? "—"}</span>;

// ⑨ 알림 상세. 값은 제공 01 기준만 보인다(일별 실적·파일데이터 API 칸과 수집본 문장은 외부 데이터라 쓰지 않음).
// 처리 상태·담당자·재점검(recheck, 1차는 늘 null)은 없다.
export default function AlarmDetail({ onAsk }) {
  const { alarmId } = useParams();
  const { state } = useLocation();
  const alarm = useLoad(() => getAlarm(alarmId), alarmId);
  const back = `/alarms${state?.listSearch ? `?${state.listSearch}` : ""}`;
  const d = alarm.data;
  const hidden = d && HIDDEN_ALARM_TYPES.includes(d.alarm.type);

  return (
    <div className="w-page w-page--narrow">
      <div><Link to={back} className="rv-back"><ArrowLeft size={14} aria-hidden="true" /> 알림 목록</Link></div>
      {alarm.status === "loading" && <p className="w-loading">알림을 불러오는 중이에요.</p>}
      {alarm.status === "error" && (
        <section className="w-card" role="alert">
          <h2>{alarm.error?.status === 404 ? "이 알림을 찾을 수 없어요" : "알림을 불러오지 못했어요"}</h2>
          {alarm.error?.status === 404 ? <p className="h-muted">근거를 다시 만들면 알림 ID가 바뀔 수 있어요. 목록에서 다시 열어 주세요.</p>
            : <div><button type="button" className="h-btn h-btn--plain" onClick={alarm.reload}>다시 불러오기</button></div>}
        </section>
      )}
      {hidden && (
        <section className="w-card" role="status">
          <h2>이 알림은 화면에서 보여 주지 않아요</h2>
          <p className="h-muted">외부 API와 대조한 알림이라 제공 데이터 기준 화면에서 제외했습니다.</p>
        </section>
      )}
      {d && !hidden && <Body d={d} onAsk={onAsk} />}
    </div>
  );
}

// 위에서부터 핵심 내용(관찰 사실·설비·발생 기간·영향 일수·원인) → 비교 자료(탭) → 데이터 한계·근거 정보.
// 질문은 알림을 참고 문서로 넘긴다(11/02 회사 측 확인). 메인을 거치지 않고 아래 질문 상자에서 바로 보내며,
// 위쪽 '이 알림으로 질문하기'는 그 상자로 옮겨 간다.
function Body({ d, onAsk }) {
  const askInput = useRef(null);
  const [scrap, setScrap] = useState("idle");
  const a = d.alarm;
  const sum = d.summary ?? {};
  const cause = sum.cause_status ?? "원인 미확인";
  const title = `${a.facility_id ?? "—"} · ${a.type_label ?? typeLabel(a.type)}`;
  const lowEff = a.type === "LOW_EFFICIENCY";
  const basis = d.data_basis ?? {};

  function focusAsk() {
    askInput.current?.scrollIntoView({ block: "center", behavior: "smooth" });
    askInput.current?.focus({ preventScroll: true });
    askInput.current?.select();
  }

  async function doScrap() {
    setScrap("saving");
    try {
      await scrapAlarm(d);
      setScrap("saved");
    } catch {
      setScrap("failed");
    }
  }

  return (
    <>
      <header className="al-head">
        <div className="w-head">
          <div className="w-head__row"><h1>{title}</h1><LevelChip level={a.level} /></div>
          <p>제공 데이터 점검 결과 · {cause}</p>
        </div>
        <div className="w-actions">
          {scrap === "saved" && <span className="h-muted" role="status">보관함에 스크랩했어요</span>}
          {scrap === "failed" && <span className="h-muted" role="alert">스크랩하지 못했어요. 다시 시도해 주세요</span>}
          <button type="button" className="h-btn h-btn--plain" onClick={doScrap} disabled={scrap === "saving" || scrap === "saved"}>
            <Bookmark size={16} aria-hidden="true" /> {scrap === "saved" ? "스크랩됨" : "스크랩"}
          </button>
          <button type="button" className="h-btn h-btn--primary" onClick={focusAsk}><CircleHelp size={16} aria-hidden="true" /> 이 알림으로 질문하기</button>
        </div>
      </header>

      <section className="w-card" aria-label="핵심 내용">
        <p className="w-callout al-fact">{d.observed_fact ?? "—"}{a.type === "MISSING_ROW" && <small>0 kWh 기록과 다르며, 행이 없는 날을 0으로 채우거나 보간하지 않습니다.</small>}</p>
        <dl className="al-keys">
          <div><dt>설비</dt><dd>{a.facility_id ?? "—"}{a.facility_id && FACILITY_NAMES[a.facility_id] && <small>{FACILITY_NAMES[a.facility_id]}</small>}</dd></div>
          <div><dt>발생 기간</dt><dd>{periodText(a.period)}{!a.end_confirmed && <small>진행 중(다음 날 미공개)</small>}</dd></div>
          <div><dt>영향 일수</dt><dd>{dash(a.affected_days, "일")}</dd></div>
          <div><dt>원인</dt><dd>{cause}</dd></div>
          <div className="al-keys__wide"><dt>제공 01 기록 상태</dt><dd>{countsText(sum.provided_status_counts)}</dd></div>
        </dl>
        <AskBox label="이 알림으로 질문하기" initial={askText(a.type)} placeholder="이 알림에 대해 궁금한 내용을 입력하세요" inputRef={askInput}
          note="질문에 대한 답변은 전체 제공 데이터 기준으로 제공됩니다." onSubmit={(q) => onAsk(q, { references: [{ type: "alarm", id: a.id }] })} />
      </section>

      <Tabs d={d} lowEff={lowEff} />

      <section className="w-card al-limitcard" aria-label="데이터 한계와 근거 정보">
        <div>
          <p className="w-sub">데이터 한계</p>
          <ul className="al-limits">{LIMITS.map((t) => <li key={t}>{t}</li>)}</ul>
        </div>
        <dl className="w-kv">
          <dt>근거 생성 시각</dt><dd>{a.detected_at ? `${formatDateTime(a.detected_at)} KST` : "—"}</dd>
          <dt>근거 기준</dt><dd>{DETECTION_LABEL[a.detection_basis] ?? a.detection_basis ?? "—"}</dd>
          <dt>자료 기준</dt><dd>~{basis.public_until ?? "—"} · {basis.mode === "replay" ? "리플레이" : "일반"}</dd>
        </dl>
      </section>
      <p className="w-foot"><span>처리 상태 · 담당자 · 자동 재점검 기능은 제공하지 않습니다.</span></p>
    </>
  );
}

// 비교 탭. 효율 저하일은 날씨를 보정하지 않은 발전량 합계 비교를 숨기고 detail 의 효율·기준값을 보인다(ALERT_API.md 10절 데이터 쪽 권장).
function Tabs({ d, lowEff }) {
  const tabs = lowEff
    ? [["daily", "일별대조표"], ["eff", "효율 대조"], ["cand", "같은 날 후보 설비"]]
    : [["daily", "일별대조표"], ["around", "전후 7일"], ["peers", "같은 날 다른 설비"], ["same", "직전 같은 길이"]];
  const [tab, setTab] = useState("daily");
  return (
    <section className="w-card">
      <div className="al-tabs" role="tablist">
        {tabs.map(([k, label]) => <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? "is-on" : ""} onClick={() => setTab(k)}>{label}</button>)}
      </div>
      <div role="tabpanel">
        {tab === "daily" && <Daily d={d} />}
        {tab === "around" && <Around cmp={d.comparisons?.before_after} />}
        {tab === "peers" && <Peers cmp={d.comparisons?.peers_same_day} />}
        {tab === "same" && <SameLength cmp={d.comparisons} />}
        {tab === "eff" && <Efficiency detail={d.detail} />}
        {tab === "cand" && <Candidates detail={d.detail} />}
      </div>
    </section>
  );
}

function Daily({ d }) {
  const rows = d.daily ?? [];
  return (
    <>
      <p className="h-muted">해당 날짜의 제공 발전량과 기록 상태입니다(제공 01, 단위 보정 완료).</p>
      <div className="al-scroll">
        <table className="al-table">
          <thead><tr><th>날짜</th><th>설비</th><th>제공 발전량(kWh)</th><th>설비용량(kW)</th><th>기록 상태</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.date}>
                <td>{formatDate(r.date)}</td><td>{d.alarm.facility_id}</td>
                <td className="num">{dash(r.provided?.generation_kwh)}</td><td className="num">{dash(r.provided?.capacity_kw)}</td>
                <td><StatusChip status={r.provided?.status} /></td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={5} className="w-empty">일별 기록이 없어요.</td></tr>}
          </tbody>
        </table>
      </div>
    </>
  );
}

const reasonText = (s) => (s.sum_complete ? "기대 일수 모두 값 있음" : s.not_comparable_reason ?? "값이 없는 날이 있음");

function Around({ cmp }) {
  const segs = cmp?.segments ?? [];
  if (segs.length === 0) return <p className="w-empty">전후 비교 자료가 없어요.</p>;
  // 리플레이: 기준일 뒤 날짜는 data가 이후 구간에서 빼고 일수만 알려 준다(빠진 날로 세지 않음)
  const unpublished = segs.find((s) => s.name === "after")?.unpublished_days ?? 0;
  return (
    <>
      <p className="h-muted">알림 기간과 앞뒤 {formatRaw(cmp.window_days)}일의 제공 발전량입니다. 증감률은 계산하지 않습니다.</p>
      <div className="al-scroll">
        <table className="al-table">
          <thead><tr><th>구간</th><th>기간</th><th>값 있는 날 / 기대 일수</th><th>상태별 일수</th><th>합계(kWh)</th><th>합계 비교</th></tr></thead>
          <tbody>
            {segs.map((s) => (
              <tr key={s.name} className={s.name === "event" ? "is-event" : ""}>
                <td>{s.label}</td><td>{s.calendar_days === 0 ? "공개 전" : periodText(s)}</td><td className="num">{formatRaw(s.valid_days)} / {formatRaw(s.expected_days)}</td>
                <td>{countsText(s.status_counts)}</td><td className="num">{dash(s.sum_kwh)}</td><td>{reasonText(s)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {unpublished > 0 && <p className="h-muted">기준일 뒤 {formatRaw(unpublished)}일은 아직 공개되지 않아 이후 구간에서 뺐습니다(빠진 날로 세지 않습니다).</p>}
      <p className="h-muted">구간 합계는 양쪽 모두 기대 일수에 값이 다 있을 때만 나란히 볼 수 있습니다.</p>
    </>
  );
}

function Peers({ cmp }) {
  const rows = cmp?.by_date ?? [];
  if (rows.length === 0) return <p className="w-empty">같은 날 다른 설비 자료가 없어요.</p>;
  return (
    <>
      <p className="h-muted">알림 날짜에 다른 설비의 제공 01 기록 상태입니다. 같은 상태가 있어도 공통 원인으로 판정하지 않습니다.</p>
      <div className="al-scroll">
        <table className="al-table">
          <thead><tr><th>날짜</th><th>상태별 설비</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.date}>
                <td>{formatDate(r.date)}</td>
                <td className="al-peers">
                  {Object.entries(r.facilities_by_status ?? {}).map(([status, ids]) => (
                    <span key={status}><StatusChip status={status} /> {ids.map((id) => <Fragment key={id}>{id === cmp.alert_facility_id ? <strong>{id}</strong> : id}{" "}</Fragment>)}</span>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function SegBox({ title, seg }) {
  return (
    <div className="w-box al-segbox">
      <span className="h-muted">{title}</span>
      <strong>{seg ? periodText(seg) : "—"}</strong>
      <div className="al-segval"><b>{dash(seg?.sum_kwh)}</b> <small>kWh</small></div>
      <small className="h-muted">{seg ? `값 있는 날 ${formatRaw(seg.valid_days)} / 기대 ${formatRaw(seg.expected_days)}일 · ${reasonText(seg)}` : "자료 없음"}</small>
    </div>
  );
}

function SameLength({ cmp }) {
  const event = cmp?.before_after?.segments?.find((s) => s.name === "event");
  const prev = cmp?.previous_same_length?.segment;
  const both = event?.sum_complete && prev?.sum_complete;
  return (
    <>
      <p className="h-muted">알림 기간과 같은 길이의 직전 구간입니다 · 비교 길이 {dash(cmp?.previous_same_length?.window_days, "일")}(최대 31일).</p>
      <div className="al-vs">
        <SegBox title="대상 구간" seg={event} />
        <span className="al-vs__mark" aria-hidden="true">vs</span>
        <SegBox title="직전 구간" seg={prev} />
      </div>
      <p className="h-muted">{both ? "두 구간 모두 값이 다 있어 합계를 나란히 볼 수 있습니다. 증감률은 계산하지 않습니다." : "한쪽 구간에 값이 없는 날이 있어 합계를 비교하지 않습니다."}</p>
    </>
  );
}

function Efficiency({ detail }) {
  const rows = detail?.daily ?? [];
  if (rows.length === 0) return <p className="w-empty">효율 대조 자료가 없어요.</p>;
  return (
    <>
      <p className="h-muted">맑은 날 효율(kWh/kW/MJ)을 같은 설비 직전 60일 맑은 날 효율 중앙값(기준값)과 비교했습니다(규칙 {detail.rule_version ?? "—"}). 원인은 판정하지 않습니다.</p>
      <div className="al-scroll">
        <table className="al-table">
          <thead><tr><th>날짜</th><th>효율</th><th>기준값</th><th>비율</th><th>비교일(수)</th><th>평균전운량</th><th>강수(mm)</th><th>일사(MJ)</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.date} className={r.date === detail.representative_date ? "is-event" : ""}>
                <td>{formatDate(r.date)}</td><td className="num">{dash(r.efficiency)}</td><td className="num">{dash(r.baseline)}</td><td className="num">{dash(r.ratio)}</td>
                <td>{r.comparison_start ? `${formatDate(r.comparison_start)}~${formatDate(r.comparison_end)}` : "—"} ({dash(r.comparison_days, "일")})</td>
                <td className="num">{dash(r.cloud)}</td><td className="num">{dash(r.rain_mm)}</td><td className="num">{dash(r.irradiance_mj)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {detail.data_caveats?.length > 0 && <p className="w-info w-info--warn"><Info size={16} aria-hidden="true" /> 비교에 2025년 상반기 단위 보정 구간이 들어 있습니다.</p>}
    </>
  );
}

function Candidates({ detail }) {
  const peers = detail?.same_day_facilities ?? [];
  const prior = detail?.prior_alerts ?? [];
  return (
    <>
      <p className="h-muted">나란히 보여 주는 사실이며 공통 원인으로 판정하지 않습니다.</p>
      <dl className="w-kv">
        <dt>같은 날 후보 설비</dt><dd>{peers.length ? peers.join(", ") : "없음"}</dd>
        <dt>직전 3일 안 누락·0값 알림</dt>
        <dd>{prior.length ? prior.map((p) => <Fragment key={p.alert_id}><Link to={`/alarms/${encodeURIComponent(p.alert_id)}`}>{p.alert_id}</Link>{" "}</Fragment>) : "없음"}</dd>
      </dl>
    </>
  );
}
