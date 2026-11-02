import { md } from "./reportText.js";

// 설비별 표의 용량 기록값 변경 표시. checks.capacity_changes(보고 기간 안에서 01 용량이 직전 기록과 달라진 날)를
// 그대로 보인다. 변경 사유는 판단하지 않는다(CAPACITY_CHANGE 알림과 같은 입장).
// 기간에 변경이 하나라도 있으면 모든 행에 같은 너비 칸을 두어 용량 숫자 열이 어긋나지 않게 한다.
export function CapacityChip({ changes, facilityId }) {
  if (changes.length === 0) return null;
  const mine = changes.filter((c) => c.facility_id === facilityId);
  const title = mine.map((c) => `${md(c.date)} ${c.from.display} → ${c.to.display} ${c.to.display_unit ?? "kW"}`).join(", ");
  return (
    <span className="rw-capslot">
      {mine.length > 0 && <span className="rw-chip rw-chip--calc rw-capchip" title={`용량 기록값 변경 ${title}`}>변경</span>}
    </span>
  );
}

export function CapacityNote({ changes }) {
  if (changes.length === 0) return null;
  const items = changes.map((c) => `${c.facility_id} ${md(c.date)} ${c.from.display} → ${c.to.display} ${c.to.display_unit ?? "kW"}`);
  return <p className="rw-muted">기간 중 용량 기록값 변경: {items.join(", ")}. 변경 사유는 판단하지 않습니다.</p>;
}
