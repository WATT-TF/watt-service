import { useEffect, useRef, useState } from "react";
import { Navigate, Outlet, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";

import { getQueryResult, runQuery, scrapQuery } from "./api/queries.js";
import { RequireAuth } from "./components/AuthProvider.jsx";
import BottomBar from "./components/BottomBar.jsx";
import { MobileTabBar, MobileTopBar, PcViewReturn } from "./components/MobileShell.jsx";
import TopBar from "./components/TopBar.jsx";
import { DEFAULT_SCOPE, EMPTY_CONDITION } from "./lib/facilities.js";
import { useDataStatus } from "./lib/hooks.js";
import { setPcView, useIsMobile, usePcView } from "./lib/mobile.js";
import AlarmDetail from "./pages/AlarmDetail.jsx";
import AlarmsList from "./pages/AlarmsList.jsx";
import Answer from "./pages/Answer.jsx";
import DocsList from "./pages/DocsList.jsx";
import DocViewer from "./pages/DocViewer.jsx";
import DSearch from "./pages/DSearch.jsx";
import Home from "./pages/Home.jsx";
import Landing from "./pages/Landing.jsx";
import LogDetail from "./pages/LogDetail.jsx";
import Login from "./pages/Login.jsx";
import LogsList from "./pages/LogsList.jsx";
import Report from "./pages/Report.jsx";
import Reports from "./pages/Reports.jsx";
import Signup from "./pages/Signup.jsx";
import SmpOverview from "./pages/SmpOverview.jsx";

// 로그인한 뒤의 공용 틀: 상단바(COM_01) · 본문 · 하단바(COM_02). 데이터 상태는 여기서 한 번만 부른다.
// 휴대폰 화면(767px 이하)은 짧은 상단바 + 하단 탭바(MobileShell). 본문(Outlet)은 같은 자리라 폭이 바뀌어도 입력·필터가 남는다.
// 운영보고서 "PC 화면으로 보기" 중에는 PC 틀을 그대로 쓰고, 보고서 화면을 벗어나면 PC 보기를 끈다.
function Layout({ toast }) {
  const data = useDataStatus();
  const mobile = useIsMobile();
  const pcView = usePcView();
  const { pathname } = useLocation();
  useEffect(() => { if (pcView && !pathname.startsWith("/reports/")) setPcView(false); }, [pcView, pathname]);
  return (
    <div className={mobile ? "m-app" : undefined} style={{ minHeight: "100vh", display: "flex", flexDirection: "column" }}>
      {mobile ? <MobileTopBar data={data} /> : <TopBar data={data} />}
      <main style={{ flex: 1, display: "flex", flexDirection: "column" }}>
        <Outlet context={data} />
      </main>
      <BottomBar asOfDate={data.asOfDate} publicUntil={data.publicUntil} replay={data.replay} />
      {mobile && <MobileTabBar />}
      {pcView && !mobile && <PcViewReturn />}
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  );
}

// 예전 계산·검증 근거 주소(/reports/:docId/basis)는 보고서 보기의 마지막 탭으로 옮겼다. 저장된 주소는 그 탭으로 보낸다.
function BasisRedirect() {
  const { docId } = useParams();
  return <Navigate to={`/reports/${encodeURIComponent(docId)}?tab=basis`} replace />;
}

// 화면 경로는 fe/handoff/팀원_전달사항.md 0절과 같다.
// 답변 카드·설비·기간은 여기 메모리에 두어 화면을 오가도 남는다. 새로고침하면 메모리는 비고,
// 질문과 근거 주소(?q=질의 ID)에 남은 답만 서버에서 다시 읽는다(restore).
// 메인 조회 조건(condition, 기본 미지정)은 질문과 근거 화면의 설비·기간(scope)과 따로 둔다.
export default function App() {
  const navigate = useNavigate();
  const [scope, setScope] = useState(DEFAULT_SCOPE);
  const [condition, setCondition] = useState(EMPTY_CONDITION);
  const [cards, setCards] = useState([]); // 위로 갈수록 최신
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
    return result; // 질문과 근거의 이어서 질문하기가 실패 때 입력을 되살리는 데 쓴다
  }

  // 저장된 질의를 카드로 되살린다. queryIds 는 오래된 것부터, 되살린 카드는 지금 카드들보다 최신 쪽에 둔다.
  // 읽지 못한 ID(404·오류)는 건너뛰고, 되살린 개수를 돌려준다.
  async function restore(queryIds) {
    const results = await Promise.all(queryIds.map((qid) => getQueryResult(qid).catch(() => null)));
    const found = results.filter(Boolean).map((r) => ({ ...r, id: `r-${r.queryId}`, status: r.state }));
    setCards((list) => [...found.filter((c) => !list.some((x) => x.queryId === c.queryId)).reverse(), ...list]);
    return found.length;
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

  // 브라우저 기록이 있으면 이전 화면으로, 없으면(주소로 바로 연 경우) 메인으로.
  const goBack = () => (window.history.state?.idx > 0 ? navigate(-1) : navigate("/"));

  const layout = (
    <RequireAuth>
      <Layout toast={toast} />
    </RequireAuth>
  );

  return (
    <Routes>
      <Route path="/landing" element={<Landing />} />
      <Route path="/login" element={<Login />} />
      <Route path="/signup" element={<Signup />} />
      <Route element={layout}>
        <Route index element={
          <Home condition={condition} onCondition={setCondition} scope={scope} onScope={setScope} onAsk={ask} />
        } />
        <Route path="alarms" element={<AlarmsList />} />
        <Route path="alarms/:alarmId" element={<AlarmDetail onAsk={ask} />} />
        <Route path="reports" element={<Reports />} />
        <Route path="reports/:docId" element={<Report onAsk={ask} />} />
        <Route path="reports/:docId/basis" element={<BasisRedirect />} />
        <Route path="questions" element={
          <DSearch scope={scope} onScope={setScope} onBack={goBack} onAsk={(q) => ask(q)} />
        } />
        <Route path="questions/answer" element={
          <Answer cards={cards} scope={scope} onScope={setScope} onAsk={ask} onScrap={scrap} onRestore={restore} />
        } />
        <Route path="smp" element={<SmpOverview />} />
        <Route path="docs" element={<DocsList onAsk={ask} />} />
        <Route path="docs/:docId" element={<DocViewer />} />
        <Route path="logs" element={<LogsList />} />
        <Route path="logs/:queryId" element={<LogDetail onAsk={ask} />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
