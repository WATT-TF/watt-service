import { BarChart3, CalendarDays, ChevronRight, CircleAlert, Database, Info } from "lucide-react";
import { useNavigate, useOutletContext, useSearchParams } from "react-router-dom";

import { IS_MOCK, getAlarmSummary, listAlarms } from "../api/queries.js";
import WPager from "../components/WPager.jsx";
import { LevelChip } from "../components/WChips.jsx";
import { ALARM_LEVELS, periodText, shownTypes, typeLabel } from "../lib/alarms.js";
import { FACILITIES } from "../lib/facilities.js";
import { useLoad } from "../lib/hooks.js";
import { formatRaw } from "../lib/labels.js";

const dash = (v) => (v == null ? "—" : formatRaw(v));

function readQuery(p) {
  return {
    type: p.get("type") ?? "",
    level: ALARM_LEVELS.includes(p.get("level")) ? p.get("level") : "",
    facility: p.get("facility") ?? "",
    start: p.get("start") ?? "",
    end: p.get("end") ?? "",
    page: Math.max(1, Number(p.get("page")) || 1),
  };
}
const toParams = (q) => Object.fromEntries(Object.entries(q).filter(([k, v]) => v && !(k === "page" && v === 1)).map(([k, v]) => [k, String(v)]));

function Tile({ icon, tone, title, value, unit, sub }) {
  const Icon = icon;
  return (
    <div className="w-tile">
      <span className={`w-tile__icon${tone ? ` w-tile__icon--${tone}` : ""}`}><Icon size={24} aria-hidden="true" /></span>
      <div><span>{title}</span><strong>{value} {unit && <small>{unit}</small>}</strong>{sub && <em>{sub}</em>}</div>
    </div>
  );
}

// ⑧ 알림 조회. 제공 데이터 점검 결과이며 원인은 판정하지 않는다. 처리 상태·담당자·읽음은 없다(be 1차 범위).
// 유형 목록은 적재에서 읽고(A1 전체 요약), 외부 API 대조 알림은 빼고 보낸다(lib/alarms.js).
export default function AlarmsList() {
  const navigate = useNavigate();
  const basis = useOutletContext();
  const [params, setParams] = useSearchParams();
  const query = readQuery(params);
  const key = params.toString();

  const catalog = useLoad(() => getAlarmSummary({}), "alarm-types");
  const types = catalog.data ? shownTypes(catalog.data.by_type) : null;
  const ready = types && types.length > 0;
  const typeKey = types?.join(",") ?? null;
  const pickType = types?.includes(query.type) ? query.type : "";
  const filter = { types: pickType ? [pickType] : types, level: query.level, facilityId: query.facility, start: query.start, end: query.end };

  const summary = useLoad(() => getAlarmSummary({ types }), ready ? `sum:${typeKey}` : null);
  const list = useLoad(() => listAlarms({ ...filter, page: query.page }), ready ? `list:${typeKey}?${key}` : null);
  const apply = (patch) => setParams(toParams({ ...query, page: 1, ...patch }));

  const s = summary.data;
  const items = list.data?.items ?? [];
  const empty = types && types.length === 0;
  const loadError = catalog.status === "error" || summary.status === "error";

  return (
    <div className="w-page">
      <header className="w-head">
        <div className="w-head__row"><h1>알림 조회</h1>{IS_MOCK && <span className="w-badge w-badge--warn">목업 값</span>}</div>
        <p>제공 데이터 점검 결과 · 원인 미확인</p>
      </header>

      <div className="w-tiles">
        <Tile icon={BarChart3} title="전체" value={empty ? 0 : dash(s?.total)} unit="건" />
        <Tile icon={CircleAlert} tone="partial" title="확인 요청" value={empty ? 0 : dash(s ? s.by_level["확인 요청"] ?? 0 : null)} unit="건" />
        <Tile icon={Info} tone="neutral" title="정보" value={empty ? 0 : dash(s ? s.by_level["정보"] ?? 0 : null)} unit="건" sub="확인이 필요한 건수가 아닙니다" />
        <Tile icon={Database} title="알림 많은 설비" value={s?.top_facility ? s.top_facility.facility_id : "—"}
          unit={s?.top_facility ? `${s.top_facility.count}건` : null} sub="건수 순이며 성능 평가가 아닙니다" />
      </div>
      {loadError && <p className="w-info w-info--warn" role="alert"><Info size={20} aria-hidden="true" /> 알림 집계를 불러오지 못했어요. 값을 채우지 않고 —로 둡니다. <button type="button" className="h-link" onClick={() => { catalog.reload(); summary.reload(); }}>다시 불러오기</button></p>}

      {types && types.length > 0 && (
        <section className="w-card">
          <div className="w-card__title"><h2>알림 유형별 현황</h2></div>
          <div className="al-types">
            {types.map((t) => (
              <button key={t} type="button" className={`al-type${pickType === t ? " is-on" : ""}`} aria-pressed={pickType === t}
                onClick={() => apply({ type: pickType === t ? "" : t })}>
                <span>{typeLabel(t)}</span><strong>{dash(s?.by_type?.[t] ?? (s ? 0 : null))}<small>건</small></strong>
              </button>
            ))}
          </div>
        </section>
      )}

      <section className="w-card">
        <div className="w-filters">
          <label className="w-fgroup">
            <span>알림 유형</span>
            <select className="w-select" value={pickType} onChange={(e) => apply({ type: e.target.value })} disabled={!ready}>
              <option value="">전체</option>
              {(types ?? []).map((t) => <option key={t} value={t}>{typeLabel(t)}</option>)}
            </select>
          </label>
          <label className="w-fgroup">
            <span>알림 레벨</span>
            <select className="w-select" value={query.level} onChange={(e) => apply({ level: e.target.value })}>
              <option value="">전체</option>
              {ALARM_LEVELS.map((l) => <option key={l} value={l}>{l}</option>)}
            </select>
          </label>
          <label className="w-fgroup">
            <span>설비</span>
            <select className="w-select" value={query.facility} onChange={(e) => apply({ facility: e.target.value })}>
              <option value="">전체</option>
              {FACILITIES.map((f) => <option key={f.id} value={f.id}>{f.id}</option>)}
            </select>
          </label>
          <div className="w-fgroup w-fgroup--grow">
            <span>발생 기간</span>
            <label className="w-daterange"><CalendarDays size={18} aria-hidden="true" />
              <input type="date" aria-label="발생 기간 시작" value={query.start} max={basis.publicUntil} onChange={(e) => apply({ start: e.target.value })} />~
              <input type="date" aria-label="발생 기간 끝" value={query.end} max={basis.publicUntil} onChange={(e) => apply({ end: e.target.value })} />
            </label>
            <small className="h-muted">기간은 발생 기간과 하루라도 겹치면 포함합니다.</small>
          </div>
        </div>

        <div className="w-card__title">
          <h2>{pickType ? typeLabel(pickType) : "전체 유형"} <small>· 검색 결과 {dash(list.data?.total)}건 / 전체 {dash(s?.total)}건</small></h2>
        </div>
        <div className="w-table" role="table" aria-label="알림 목록">
          <div className="w-row w-row--head al-cols" role="row">
            <span role="columnheader">설비</span><span role="columnheader">알림 내용</span><span role="columnheader">발생 기간</span>
            <span role="columnheader">영향 일수</span><span role="columnheader">알림 레벨</span><span role="columnheader" aria-label="작업" />
          </div>
          {(catalog.status === "loading" || (ready && list.status === "loading" && !list.data)) && <p className="w-loading">불러오는 중이에요.</p>}
          {list.status === "error" && <p className="w-loading" role="alert">{list.error?.status === 422 ? `조건을 확인해 주세요. ${list.error.message}` : "목록을 불러오지 못했어요."} <button type="button" className="h-link" onClick={list.reload}>다시 불러오기</button></p>}
          {empty && <p className="w-empty">표시할 알림이 없어요.</p>}
          {list.data && items.length === 0 && <p className="w-empty">조건에 맞는 알림이 없어요.</p>}
          {items.map((a) => (
            <button key={a.id} type="button" role="row" className="w-row w-row--link al-cols"
              onClick={() => navigate(`/alarms/${encodeURIComponent(a.id)}`, { state: { listSearch: key } })}>
              <span role="cell"><strong>{a.facility_id ?? "—"}</strong></span>
              <span role="cell" className="w-cut">{a.type_label ?? typeLabel(a.type)}</span>
              <span role="cell" className="w-num">{periodText(a.period)}{!a.end_confirmed && <em className="al-ongoing">진행 중(다음 날 미공개)</em>}</span>
              <span role="cell" className="w-num">{a.affected_days == null ? "—" : `${formatRaw(a.affected_days)}일`}</span>
              <span role="cell"><LevelChip level={a.level} /></span>
              <span role="cell" className="al-more">상세보기 <ChevronRight size={16} aria-hidden="true" /></span>
            </button>
          ))}
        </div>
        {list.data && items.length > 0 && <div className="w-tablefoot"><span className="h-muted">총 {list.data.total}건</span><WPager page={query.page} total={list.data.total} onPage={(page) => setParams(toParams({ ...query, page }))} /></div>}
      </section>

      <section className="w-card al-notes">
        <div>
          <p className="w-sub"><Info size={18} aria-hidden="true" /> 알림 관련 안내</p>
          <ul>
            <li>알림 건수와 영향 일수는 다릅니다.</li>
            <li>행이 없는 날을 0으로 채우지 않습니다.</li>
            <li>원인은 제공 데이터로 판정하지 않습니다.</li>
          </ul>
        </div>
        <div>
          <p className="w-sub"><Info size={18} aria-hidden="true" /> 화면 표시 기준</p>
          <ul>
            <li>제공 데이터 점검 결과만 보입니다. 외부 API 대조 알림은 표시하지 않습니다.</li>
            <li>{basis.replay ? "리플레이 알림은 be 연결 뒤 제공됩니다. 지금은 고정 근거 기준입니다." : "일반 모드: 근거 생성 시각 기준 · 리플레이 알림은 연결 후 제공"}</li>
          </ul>
        </div>
      </section>
    </div>
  );
}
