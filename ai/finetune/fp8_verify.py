"""양자화 결과(candidate)를 공식 FP8(reference)과 비교한다. 베이스 Qwen/Qwen3-8B를 같은 스크립트로 양자화해 공식
Qwen/Qwen3-8B-FP8과 대조하는 데 쓴다(스크립트가 공식 형식을 재현하는지 확인).

리포트:
- metadata: 텐서 이름 집합·dtype·shape 일치(헤더만 비교)
- fp8_byte_match: FP8 텐서 바이트 일치율(전체·텐서별 최저)
- scale_rel_error: 스케일 상대오차 |s_c − s_r| ÷ |s_r| (평균·최대)
- kept_exact: 그대로 두는 텐서(BF16 등)가 바이트까지 같은 비율
- dequant_rel_error(--original 있을 때): 복원 W ≈ q × s 와 원본의 상대 오차 ‖W' − W‖ ÷ ‖W‖, candidate·reference 각각.
  reference 값이 작으면 "스케일은 곱하는 값" 해석이 공식과 같다는 근거가 된다.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fp8_spec import FP8_DTYPE, INDEX_FILE, build_plan, compare_metadata, read_local  # noqa: E402
from quantize_fp8 import block_dequantize  # noqa: E402


class _Loader:
    """폴더의 텐서를 이름으로 하나씩 읽는다."""

    def __init__(self, model_dir: Path) -> None:
        import json

        index = model_dir / INDEX_FILE
        self._dir = model_dir
        self._map = json.loads(index.read_text())["weight_map"] if index.is_file() else None

    def get(self, name: str):
        from safetensors import safe_open

        file = self._map[name] if self._map else "model.safetensors"
        with safe_open(str(self._dir / file), framework="pt") as handle:
            return handle.get_tensor(name)


def _summary(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"mean": None, "max": None, "min": None}
    return {"mean": sum(values) / len(values), "max": max(values), "min": min(values)}


def verify(candidate: Path, reference: Path, original: Path | None = None) -> dict[str, Any]:
    import torch

    ref_config, ref_meta = read_local(reference)
    _, cand_meta = read_local(candidate)
    report: dict[str, Any] = {"metadata": compare_metadata(cand_meta, ref_meta)}
    plan = build_plan(ref_config, ref_meta)
    cand, ref = _Loader(candidate), _Loader(reference)
    orig = _Loader(original) if original else None

    byte_match, byte_match_by_tensor, scale_err_mean, scale_err_max, dq_c, dq_r = [], {}, [], [], [], []
    for name, scale_name in sorted(plan.quantized.items()):
        if name not in cand_meta or cand_meta[name].dtype != FP8_DTYPE:
            continue
        q_c, q_r = cand.get(name), ref.get(name)
        rate = (q_c.view(torch.uint8) == q_r.view(torch.uint8)).float().mean().item()
        byte_match.append(rate)
        byte_match_by_tensor[name] = rate
        s_c, s_r = cand.get(scale_name).float(), ref.get(scale_name).float()
        rel = (s_c - s_r).abs() / s_r.abs().clamp(min=1e-30)
        scale_err_mean.append(rel.mean().item())
        scale_err_max.append(rel.max().item())
        if orig:
            w = orig.get(name).float()
            norm = w.norm().clamp(min=1e-30)
            dq_c.append(((block_dequantize(q_c, s_c, plan.block) - w).norm() / norm).item())
            dq_r.append(((block_dequantize(q_r, s_r, plan.block) - w).norm() / norm).item())

    kept_same = [
        torch.equal(cand.get(n).view(torch.uint8), ref.get(n).view(torch.uint8))
        for n in sorted(plan.keep)
        if n in cand_meta and cand_meta[n] == ref_meta[n]
    ]
    worst = sorted(byte_match_by_tensor.items(), key=lambda kv: kv[1])[:5]
    report.update(
        {
            "fp8_tensors_compared": len(byte_match),
            "fp8_byte_match": {**_summary(byte_match), "worst": dict(worst)},
            "scale_rel_error": {"mean": _summary(scale_err_mean)["mean"], "max": _summary(scale_err_max)["max"]},
            "kept_exact": {"compared": len(kept_same), "rate": sum(kept_same) / len(kept_same) if kept_same else None},
        }
    )
    if orig:
        report["dequant_rel_error"] = {"candidate": _summary(dq_c), "reference": _summary(dq_r)}
    return report
