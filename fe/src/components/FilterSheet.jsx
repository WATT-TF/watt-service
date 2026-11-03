import { SlidersHorizontal } from "lucide-react";
import { useCallback, useState } from "react";

import BottomSheet from "./BottomSheet.jsx";
import { useIsMobile } from "../lib/mobile.js";

// 목록 화면의 조회 조건. PC 화면은 그 자리에 그대로 두고, 휴대폰 화면은 "필터" 버튼 + 바텀시트로 연다.
// 조건은 바꾸는 즉시 적용되고(지금 화면과 같음), 시트의 결과 보기 버튼은 닫기만 한다.
// count: 기본값과 다른 조건 수(버튼에 표시), resultText: 시트 아래 버튼 글자(예: "12건 보기")
export default function FilterSheet({ count = 0, resultText = "결과 보기", quick = null, children }) {
  const mobile = useIsMobile();
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  if (!mobile) return children;
  return (
    <>
      <div className="m-filterbar">
        <button type="button" className={`m-filterbtn${count ? " is-on" : ""}`} aria-haspopup="dialog" onClick={() => setOpen(true)}>
          <SlidersHorizontal size={16} aria-hidden="true" />필터{count > 0 && <b>{count}</b>}
        </button>
        {quick}
      </div>
      {open && (
        <BottomSheet title="필터" onClose={close}
          footer={<button type="button" className="m-sheet__done" onClick={close}>{resultText}</button>}>
          <div className="m-filters">{children}</div>
        </BottomSheet>
      )}
    </>
  );
}
