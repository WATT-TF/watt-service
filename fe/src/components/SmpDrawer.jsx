import { CalendarDays, X } from "lucide-react";
import { useEffect, useRef } from "react";

import { settleHoursLabel } from "../lib/dataDates.js";
import SmpChart from "./SmpChart.jsx";

const fmt = (v) => (typeof v === "number" ? v.toLocaleString("ko-KR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—");

// SMP 상세(오른쪽 패널). 값은 응답 그대로. 시간은 정산시간(README 37행).
export default function SmpDrawer({ smp, onClose }) {
  const panel = useRef(null);
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    panel.current?.querySelector("button")?.focus();
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="h-modal h-modal--drawer" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <aside className="h-drawer" role="dialog" aria-modal="true" aria-labelledby="smp-detail-title" ref={panel}>
        <div className="h-drawer__head">
          <h2 id="smp-detail-title">SMP 상세</h2>
          <button type="button" className="h-iconbtn" aria-label="닫기" onClick={onClose}><X size={18} /></button>
        </div>
        <p className="h-drawer__date"><CalendarDays size={16} aria-hidden="true" className="h-icon-accent" /> {smp.date} · {smp.region}</p>

        <div className="h-drawer__sec">
          <p className="h-subtitle">주간평균 SMP</p>
          <p className="h-kpi"><span className="h-kpi__value h-kpi__value--xl">{fmt(smp.weekday_avg?.value)}</span> <span className="h-kpi__unit">{smp.unit}</span></p>
          <div className="h-stats">
            <div><span>KPX 일가중평균</span><strong>{fmt(smp.kpx_weighted?.value)} <small>{smp.unit}</small></strong></div>
            <div><span>최고</span><strong>{fmt(smp.max?.value)} <small>{smp.unit}</small></strong><em>정산시간 {settleHoursLabel(smp.max?.hours)}</em></div>
            <div><span>최저</span><strong>{fmt(smp.min?.value)} <small>{smp.unit}</small></strong><em>정산시간 {settleHoursLabel(smp.min?.hours)}</em></div>
          </div>
        </div>

        <div className="h-drawer__sec">
          <p className="h-subtitle">시간대별 SMP <small className="h-muted">({smp.unit})</small></p>
          <SmpChart hourly={smp.hourly} detailed label={`${smp.date} 시간별 SMP`} />
        </div>

        <div className="h-drawer__sec h-drawer__sec--text">
          <p className="h-subtitle">자료 출처</p>
          <ul>
            <li>03 SMP 육지 일별집계 · 시간별 01~24시 열</li>
            <li>주간평균: {smp.weekday_avg?.column} (06:00~18:00 구간 평균)</li>
            <li>KPX 일가중평균: {smp.kpx_weighted?.column}</li>
            <li>{smp.source?.mode === "replay" ? `리플레이 세대 ${smp.source.replay_generation}` : "일반(비상) 경로"} · 자료 기준 {smp.source?.public_until}까지</li>
          </ul>
        </div>
        <div className="h-drawer__sec h-drawer__sec--text">
          <p className="h-subtitle">참고 사항</p>
          <ul>
            <li>시간은 정산시간(구간이 끝나는 시각)입니다. 19시 = 18:00~19:00.</li>
            <li>주간평균은 06:00~18:00 시간별 값의 평균이고, KPX 일가중평균은 KPX가 제공한 값입니다.</li>
          </ul>
        </div>
      </aside>
    </div>
  );
}
