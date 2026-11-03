import { useState } from "react";

import { PDF_ERROR_TEXT, downloadPdf, printPage } from "../api/queries.js";

// PDF 출력: 실패 이유를 숨기지 않고 보인다. 브라우저 인쇄는 따로 고른다(v2 5절).
export default function PdfButton({ id, title, disabled, className = "poc-btn poc-btn--primary poc-btn--sm" }) {
  const [error, setError] = useState(null);
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
      <button type="button" className={className} disabled={disabled}
        onClick={() => { setError(null); downloadPdf(id, title).catch((e) => setError(PDF_ERROR_TEXT[e.code] ?? PDF_ERROR_TEXT.export_failed)); }}>PDF 출력</button>
      {error && <span className="poc-caption" role="alert">{error}</span>}
      {error && <button type="button" className="poc-btn poc-btn--secondary poc-btn--sm" onClick={printPage}>브라우저 인쇄</button>}
    </span>
  );
}
