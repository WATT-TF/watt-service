import { Link, useLocation } from "react-router-dom";

import { DOCS_TABS } from "./docsMenu.js";

// 보관함 화면 맨 위 탭(문서 목록 · 운영보고서)

export default function DocsTabs() {
  const { pathname } = useLocation();
  return (
    <nav className="w-subtabs" aria-label="보관함 메뉴">
      {DOCS_TABS.map((t) => (
        <Link key={t.to} to={t.to} className={t.match(pathname) ? "is-on" : ""} aria-current={t.match(pathname) ? "page" : undefined}>{t.label}</Link>
      ))}
    </nav>
  );
}
