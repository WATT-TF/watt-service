import { useEffect, useRef, useState } from "react";
import { Navigate, Outlet, Route, Routes, useNavigate } from "react-router-dom";

import { createMonthlyReport, runQuery, scrapQuery } from "./api/queries.js";
import { RequireAuth } from "./components/AuthProvider.jsx";
import BottomBar from "./components/BottomBar.jsx";
import TopBar from "./components/TopBar.jsx";
import { DEFAULT_SCOPE, MONTH_MAX } from "./lib/facilities.js";
import { useDataStatus } from "./lib/hooks.js";
import Answer from "./pages/Answer.jsx";
import DocsList from "./pages/DocsList.jsx";
import DocViewer from "./pages/DocViewer.jsx";
import DSearch from "./pages/DSearch.jsx";
import Home from "./pages/Home.jsx";
import LogDetail from "./pages/LogDetail.jsx";
import Login from "./pages/Login.jsx";
import LogsList from "./pages/LogsList.jsx";
import Report from "./pages/Report.jsx";
import Upcoming from "./pages/Upcoming.jsx";

// 로그인한 뒤의 공용 틀: 상단바(COM_01) · 본문 · 하단바(COM_02). 데이터 상태는 여기서 한 번만 부른다.
function Layout({ toast }) {
  const data = useDataStatus();
  return (
    <div style={{ minHeight: "100vh", display: "flex", flexDirection: "column" }}>
      <TopBar data={data} />
      <main style={{ flex: 1, display: "flex", flexDirection: "column" }}>
        <Outlet context={data} />
      </main>
      <BottomBar publicUntil={data.publicUntil} replay={data.replay} />
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  );
}

// 화면 경로는 fe/handoff/팀원_전달사항.md 0절과 같다.
// 답변 카드·설비·기간은 여기 메모리에만 두어 화면을 오가도 남고, 새로고침하면 비워진다(V0 범위).
export default function App() {
  const navigate = useNavigate();
  const [scope, setScope] = useState(DEFAULT_SCOPE);
  const [month, setMonth] = useState(MONTH_MAX); // 처음 값: 자료 기준 직전 완료 월
  const [cards, setCards] = useState([]); // 위로 갈수록 최신
  const [making, setMaking] = useState(null); // 만드는 중인 월간 보고서 { status: loading|error, month, startedAt }
  const [toast, setToast] = useState(null);
  const seq = useRef(0);

  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(() => setToast(null), 2500);
    return () => clearTimeout(t);
  }, [toast]);

  // opts: { scope?, references? }. 참고 문서로 물을 때는 scope 를 보내지 않는다(둘 중 하나, be queries.py).
  async function ask(question, opts = {}) {
    const references = opts.references?.length ? opts.references : null;
    const useScope = references ? null : opts.scope === undefined ? scope : opts.scope;
    const id = `q${Date.now()}-${++seq.current}`;
    const card = { id, question, scope: useScope, references, status: "pending", startedAt: Date.now() };
    setCards((list) => [card, ...list]);
    navigate("/questions/answer");
    const result = await runQuery({ question, queryId: id, scope: useScope, references });
    setCards((list) => list.map((c) => (c.id === id ? { ...c, ...result, status: result.state } : c)));
  }

  async function scrap(card) {
    const patch = (scrapState) => setCards((list) => list.map((c) => (c.id === card.id ? { ...c, scrap: scrapState } : c)));
    patch("saving");
    try {
      await scrapQuery(card.answer, card.scope);
      patch("saved");
      setToast("보관함에 스크랩했어요");
    } catch {
      patch("idle");
      setToast("스크랩하지 못했어요. 다시 시도해 주세요");
    }
  }

  async function makeReport(target) {
    setMaking({ status: "loading", month: target, startedAt: Date.now() });
    navigate("/questions/report");
    try {
      const { document_ids: [docId] } = await createMonthlyReport(target);
      setMaking(null);
      navigate(`/questions/report/${encodeURIComponent(docId)}`, { replace: true });
    } catch {
      setMaking({ status: "error", month: target });
    }
  }

  // 브라우저 기록이 있으면 이전 화면으로, 없으면(주소로 바로 연 경우) 메인으로.
  const goBack = () => (window.history.state?.idx > 0 ? navigate(-1) : navigate("/"));

  const layout = (
    <RequireAuth>
      <Layout toast={toast} />
    </RequireAuth>
  );

  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={layout}>
        <Route index element={<Home scope={scope} onScope={setScope} onAsk={ask} />} />
        <Route path="alarms" element={<Upcoming kind="alarms" />} />
        <Route path="reports" element={<Upcoming kind="reports" />} />
        <Route path="questions" element={
          <DSearch scope={scope} onScope={setScope} month={month} onMonth={setMonth}
            onBack={goBack} onAsk={(q) => ask(q)} onMakeReport={makeReport} />
        } />
        <Route path="questions/answer" element={
          <Answer cards={cards} scope={scope} onScope={setScope} onAsk={(q) => ask(q)} onScrap={scrap} />
        } />
        <Route path="questions/report/:docId?" element={
          <Report making={making} onBack={() => navigate("/questions")} onRetry={(m) => makeReport(m)} />
        } />
        <Route path="docs" element={<DocsList />} />
        <Route path="docs/:docId" element={<DocViewer />} />
        <Route path="logs" element={<LogsList />} />
        <Route path="logs/:queryId" element={<LogDetail />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
