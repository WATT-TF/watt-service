import { X } from "lucide-react";
import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";

// 휴대폰 화면의 아래에서 올라오는 패널(필터·더 보기 메뉴). 바깥 누르기·Esc·닫기 버튼으로 닫는다.
// 상단바(sticky) 안에서 열어도 탭바 위에 오도록 body 에 바로 그린다.
export default function BottomSheet({ title, onClose, children, footer = null }) {
  const panel = useRef(null);
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    panel.current?.focus();
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  return createPortal(
    <div className="m-sheet" role="presentation">
      <button type="button" className="m-sheet__backdrop" aria-label="닫기" onClick={onClose} />
      <div className="m-sheet__panel" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={panel}>
        <span className="m-sheet__grip" aria-hidden="true" />
        <div className="m-sheet__head">
          <h2>{title}</h2>
          <button type="button" className="m-sheet__close" aria-label="닫기" onClick={onClose}><X size={20} aria-hidden="true" /></button>
        </div>
        <div className="m-sheet__body">{children}</div>
        {footer && <div className="m-sheet__foot">{footer}</div>}
      </div>
    </div>,
    document.body,
  );
}
