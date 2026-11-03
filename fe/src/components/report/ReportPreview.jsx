import { FileText, X } from "lucide-react";
import { useEffect, useMemo, useRef } from "react";

import { PREVIEW_ERROR_TEXT, getReportPreview } from "../../api/queries.js";
import { useLoad } from "../../lib/hooks.js";

// 화면 안 보고서 미리 보기: be 가 PDF 를 그리는 것과 같은 템플릿의 HTML(preview=true, 출력 기록 없음)을 iframe 에 띄운다.
// PDF blob 을 iframe 에 띄우는 방식은 휴대폰 브라우저에서 보이지 않을 수 있어 쓰지 않는다(11/03 회신).
// sandbox 는 allow-same-origin 만(스크립트 없음): 앱이 이미 받은 Pretendard GOV 글꼴 파일을 같은 출처로 읽어 PDF 와 같은 글꼴로 그린다.

// 앱 문서에 올라온 Pretendard GOV @font-face 규칙(가변 글꼴 부분 집합)을 모아 미리 보기 머리에 넣는다. 못 읽으면 기본 글꼴.
function appFontCss() {
  const rules = [];
  for (const sheet of document.styleSheets) {
    let list;
    try {
      list = sheet.cssRules;
    } catch {
      continue; // 다른 출처 스타일시트는 규칙을 읽을 수 없다
    }
    const base = sheet.href ?? document.baseURI; // 글꼴 주소가 스타일시트 기준 상대 경로여도 iframe 에서 같은 파일을 가리키게
    for (const r of list) {
      if (!(r instanceof CSSFontFaceRule) || !/Pretendard GOV/i.test(r.style.getPropertyValue("font-family"))) continue;
      rules.push(r.cssText.replace(/url\((["']?)([^"')]+)\1\)/g, (_, q, u) => `url("${new URL(u, base).href}")`));
    }
  }
  if (rules.length === 0) return "";
  return `${rules.join("\n")}\n:root { --rpt-font: "Pretendard GOV Variable", "Pretendard GOV", "Pretendard", sans-serif; }`;
}

function withAppFont(html) {
  const css = appFontCss();
  return css ? html.replace("</head>", `<style>${css}</style></head>`) : html;
}

export default function ReportPreview({ docId, onClose, onPdf }) {
  const page = useLoad(() => getReportPreview(docId), docId);
  const srcDoc = useMemo(() => (page.data ? withAppFont(page.data) : null), [page.data]);
  const dialog = useRef(null);

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    dialog.current?.querySelector("button")?.focus();
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="h-modal rp-modal" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="rp-dialog" role="dialog" aria-modal="true" aria-labelledby="rp-title" ref={dialog}>
        <div className="rp-head">
          <div>
            <h2 id="rp-title">보고서 미리 보기</h2>
            <p className="h-muted">PDF와 같은 양식이에요. 쪽 나눔은 내려받은 PDF에서 확인하세요.</p>
          </div>
          <div className="rp-head__actions">
            <button type="button" className="h-btn h-btn--primary" onClick={onPdf}><FileText size={16} aria-hidden="true" />PDF 내려받기</button>
            <button type="button" className="h-iconbtn" aria-label="닫기" onClick={onClose}><X size={16} /></button>
          </div>
        </div>
        {page.status === "loading" && <p className="w-loading rp-state" role="status">미리 보기를 만드는 중이에요.</p>}
        {page.status === "error" && (
          <div className="rp-state" role="alert">
            <p>{PREVIEW_ERROR_TEXT[page.error?.code] ?? PREVIEW_ERROR_TEXT.export_failed}</p>
            {page.error?.code === "export_failed" && <button type="button" className="h-btn h-btn--plain" onClick={page.reload}>다시 시도</button>}
          </div>
        )}
        {srcDoc && <iframe className="rp-frame" title="보고서 미리 보기" sandbox="allow-same-origin" srcDoc={srcDoc} />}
      </div>
    </div>
  );
}
