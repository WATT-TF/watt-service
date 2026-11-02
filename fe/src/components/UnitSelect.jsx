import { RotateCw } from "lucide-react";
import { useRef, useState } from "react";

import { FACILITY_NAMES } from "../lib/facilities.js";
import { useDismiss } from "../lib/hooks.js";

const PLANTS = [["BR", "보령"], ["SB", "신보령"]];
const plantName = (id) => PLANTS.find(([p]) => id.startsWith(`${p}-`))?.[1] ?? "";
const shortCode = (id) => id.replace(/^[A-Z]+-/, "");

// 메인 조회 조건 · 설비(MAIN v4). 기본은 미지정. 누르는 즉시 선택·해제되고 "적용"은 닫기만 한다(시안 동작).
// 목록은 /api/facilities(리플레이면 시계 기준으로 잘림), 묶음은 ID 앞자리(BR 보령·SB 신보령), 이름은 FE 정의.
// 선택한 설비는 버튼 뒤에 칩으로 하나씩 붙고, 칩 × 는 그 설비만 해제한다. 바깥 누르기·Esc 로 닫는다.
export default function UnitSelect({ list, selected, onChange }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useDismiss(box, open, () => setOpen(false));

  const ids = (list.data ?? []).map((f) => f.id);
  const groups = PLANTS.map(([p, name]) => ({ p, name, ids: ids.filter((id) => id.startsWith(`${p}-`)) })).filter((g) => g.ids.length);
  const inOrder = (pick) => ids.filter(pick); // 목록 순서를 지킨다
  const toggle = (id) => onChange(selected.includes(id) ? selected.filter((x) => x !== id) : inOrder((x) => selected.includes(x) || x === id));
  function toggleGroup(g) {
    const all = g.ids.every((id) => selected.includes(id));
    const rest = selected.filter((x) => !g.ids.includes(x));
    onChange(all ? rest : inOrder((x) => rest.includes(x) || g.ids.includes(x)));
  }
  const active = selected.length > 0 || open;

  return (
    <div className="v4-unit" ref={box}>
      <button type="button" className={`v4-cond-chip v4-cond-chip--unit${active ? " is-active" : ""}`}
        aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="v4-cond-chip__label">설비</span>
        <span className="v4-cond-chip__value">{selected.length ? `${selected.length}기 선택` : "지정 안 함"}</span>
        <span className="v4-caret" aria-hidden="true">{open ? "▲" : "▼"}</span>
      </button>
      {selected.map((id) => (
        <span key={id} className="v4-unit-chip" title={FACILITY_NAMES[id] ?? id}>
          <span className="v4-unit-chip__plant">{plantName(id)}</span>{shortCode(id)}
          <button type="button" aria-label={`${id} 해제`} onClick={() => onChange(selected.filter((x) => x !== id))}>×</button>
        </span>
      ))}
      {open && (
        <div className="v4-dropdown" role="dialog" aria-label="설비 선택">
          {list.status === "loading" && <p className="v4-dropdown__msg">설비 목록을 불러오는 중이에요.</p>}
          {list.status === "error" && (
            <p className="v4-dropdown__msg">
              설비 목록을 불러오지 못했어요.
              <button type="button" className="v4-retry" onClick={list.reload}><RotateCw size={14} aria-hidden="true" /> 다시 시도</button>
            </p>
          )}
          {list.status === "done" && groups.map((g) => {
            const n = g.ids.filter((id) => selected.includes(id)).length;
            return (
              <div key={g.p} role="group" aria-label={g.name}>
                <div className="v4-dropdown__ghead">
                  <b>{g.name}</b>
                  <span className="v4-mono-meta">{n} / {g.ids.length}</span>
                  <button type="button" className="v4-link-primary v4-ml-auto" onClick={() => toggleGroup(g)}>
                    {n === g.ids.length ? "전체 해제" : "전체 선택"}
                  </button>
                </div>
                <div className="v4-dropdown__opts">
                  {g.ids.map((id) => {
                    const on = selected.includes(id);
                    return (
                      <button key={id} type="button" role="checkbox" aria-checked={on} title={FACILITY_NAMES[id] ?? id}
                        className={`v4-opt${on ? " is-on" : ""}`} onClick={() => toggle(id)}>
                        <span className="v4-opt__cb" aria-hidden="true" />{id}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
          <div className="v4-dropdown__foot">
            <button type="button" className="v4-btn-primary v4-btn-sm" onClick={() => setOpen(false)}>적용</button>
          </div>
        </div>
      )}
    </div>
  );
}
