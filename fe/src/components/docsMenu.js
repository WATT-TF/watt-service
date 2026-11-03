// 보관함 하위 메뉴: 문서 목록 · 운영보고서. 상단바 보관함 하위 메뉴와 두 화면 맨 위 탭(DocsTabs)이 같은 목록을 쓴다.
export const DOCS_TABS = [
  { to: "/docs", label: "문서 목록", match: (p) => p.startsWith("/docs") },
  { to: "/reports", label: "운영보고서", match: (p) => p.startsWith("/reports") },
];
