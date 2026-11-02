import { LEVEL_CHIP } from "../lib/alarms.js";
import { ANSWER_CHIP, RESULT_CHIP } from "../lib/chips.js";

// 상태 칩: 색 + 아이콘 + 단어(표는 lib/chips.js).

function Chip({ spec, fallback }) {
  if (!spec) return <span className="w-chip">{fallback ?? "—"}</span>;
  const { label, cls, Icon, title } = spec;
  return <span className={`w-chip${cls ? ` w-chip--${cls}` : ""}`} title={title}><Icon aria-hidden="true" />{label}</span>;
}

export const ResultChip = ({ result }) => <Chip spec={RESULT_CHIP[result]} fallback={result} />;
export const AnswerChip = ({ status }) => <Chip spec={ANSWER_CHIP[status]} fallback={status} />;
export const LevelChip = ({ level }) => <Chip spec={LEVEL_CHIP[level]} fallback={level} />;
