import { CircleMinus } from "lucide-react";

// 생성할 때 끈 절(v2.1 9-5: "이 절은 생성 시 제외했습니다").
export default function Excluded({ name }) {
  return <p className="rw-box rw-excluded"><CircleMinus size={18} aria-hidden="true" />{name}은 생성 시 제외했습니다.</p>;
}
