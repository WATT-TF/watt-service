import { CalendarDays, Calculator, Database, Info, Settings } from "lucide-react";
import { useState } from "react";
import { useOutletContext, useSearchParams } from "react-router-dom";

import { IS_MOCK } from "../api/queries.js";
import DocsTabs from "../components/DocsTabs.jsx";
import ReportCreate from "../components/ReportCreate.jsx";
import ReportList from "../components/ReportList.jsx";

const KINDS = ["", "weekly", "monthly"];
function readQuery(p) {
  return {
    kind: KINDS.includes(p.get("kind")) ? p.get("kind") : "",
    q: p.get("q") ?? "",
    page: Math.max(1, Number(p.get("page")) || 1),
  };
}
const toParams = (q) => Object.fromEntries(Object.entries(q).filter(([k, v]) => v && !(k === "page" && v === 1)).map(([k, v]) => [k, String(v)]));

// 생성 기준(채택 시안 문구). 2번은 v2.1 9-7 확정 문구("실제 데이터" → 제공 데이터), 3번은 지금 자료 모드를 따른다.
function Criteria({ replay }) {
  const rows = [
    { Icon: CalendarDays, title: "완결된 주·월만", text: "주간은 월~일, 월간은 해당 월 전체가 완료된 경우만 보고서를 생성할 수 있습니다." },
    { Icon: Calculator, title: "숫자는 제공 데이터로 계산", text: "보고서의 모든 수치는 제공 데이터(01~04)로 코드가 계산해 표시됩니다." },
    replay
      ? { Icon: Database, title: "리플레이 기준 알림 근거", text: "현재 화면은 리플레이 자료 기준일까지의 데이터로 생성됩니다. 알림 및 분석도 같은 기준을 따릅니다." }
      : { Icon: Database, title: "일반 모드 고정 알림 근거", text: "현재 화면은 일반 모드 기준 데이터로 생성됩니다. 알림 및 분석도 일반 모드를 기준으로 합니다." },
    { Icon: Info, title: "자료 부족은 별도 표시", text: "해당 기간에 데이터가 부족한 경우, 보고서 내에 별도 안내로 표시됩니다." },
  ];
  return (
    <section className="w-card r-criteria" aria-labelledby="r-criteria-title">
      <h2 id="r-criteria-title" className="r-cardtitle">생성 기준</h2>
      <ul>
        {rows.map((row) => (
          <li key={row.title}>
            <span className="r-circle"><row.Icon size={18} aria-hidden="true" /></span>
            <div><strong>{row.title}</strong><p>{row.text}</p></div>
          </li>
        ))}
      </ul>
    </section>
  );
}

// 운영보고서 ① 보고서 생성·목록(P3-F03, 채택 시안 1_보고서생성_목록_v2). 주간 팀내·월간 운영진 2종.
// 만들기는 POST /api/documents/reports(BE 전달 자료 2-1), 목록은 GET /api/documents?format=report.
export default function Reports() {
  const basis = useOutletContext();
  const [params, setParams] = useSearchParams();
  const query = readQuery(params);
  const [created, setCreated] = useState(null);

  function onCreated(id) {
    setCreated(id);
    setParams(toParams({ ...query, page: 1 })); // 새 문서가 보이게 첫 쪽으로
  }

  return (
    <div className="w-page r-page">
      <DocsTabs />
      <header className="r-head">
        <div>
          <h1>운영보고서</h1>
          <p>주간 팀 검토와 월간 운영진 보고를 한곳에서</p>
        </div>
        <div className="r-head__basis">
          <span>자료 기준 ~{basis.publicUntil} · {basis.replay ? "리플레이" : "일반"}</span>
          {IS_MOCK && <span className="r-pill"><Info size={15} aria-hidden="true" />목업 값 · 서비스 실행 결과 아님</span>}
        </div>
      </header>

      <div className="r-top">
        <ReportCreate publicUntil={basis.publicUntil} ready={basis.loaded} onCreated={onCreated} onBasisStale={basis.refresh} />
        <Criteria replay={basis.replay} />
      </div>

      <ReportList query={query} onQuery={(patch) => setParams(toParams({ ...query, ...patch }))} reloadKey={created} highlight={created} />

      <section className="w-card r-auto" aria-label="자동 보고서">
        <span className="r-circle r-circle--lg"><Settings size={18} aria-hidden="true" /></span>
        <div className="r-auto__title">
          <strong>자동 보고서</strong>
          <p>리플레이 진행 후 보고서 채우기 명령 실행 · 현재 세대만 대상</p>
        </div>
        <div className="r-auto__note">
          <Info size={18} aria-hidden="true" />
          <p>자동 보고서는 수동 실행 후 리플레이가 완료되면 보고서 내용을 채웁니다.<br />현재 세대만을 대상으로 처리됩니다.</p>
        </div>
        <span className="r-auto__side">명령 실행 · 화면 버튼 없음</span>
      </section>
    </div>
  );
}
