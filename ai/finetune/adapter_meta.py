"""어댑터 메타데이터의 베이스 모델을 HF id로 고정한다(torch 없이 쓰는 순수 함수 + 파일 고치기).

PEFT는 `--base`로 받은 값을 그대로 `adapter_config.json`의 `base_model_name_or_path`와 README 머리말
`base_model:`에 쓴다. 로컬 경로(예: `/workspace/models/Qwen3-8B`)가 들어가면 HF 업로드가 README 메타데이터 검사에서 거부된다.
`train_lora.py`가 저장 직후 부른다. 이미 저장된 어댑터는 직접 고친다:

    python ai/finetune/adapter_meta.py out/lora_e1/adapter --base-id Qwen/Qwen3-8B
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

_HF_ID = re.compile(r"^[A-Za-z0-9][\w.-]*/[\w.-]+$")


class AdapterMetaError(ValueError):
    pass


def resolve_base_id(base: str, base_id: str | None, *, base_is_dir: bool) -> str:
    """어댑터에 적을 HF id. 명시값이 우선이고, 없으면 `--base`가 로컬 폴더가 아닐 때만 그 값을 쓴다."""
    chosen = base_id or (None if base_is_dir else base)
    if chosen is None:
        raise AdapterMetaError(f"--base가 로컬 폴더({base})라 어댑터에 적을 HF id가 필요하다: --base-id Qwen/Qwen3-8B")
    if not _HF_ID.match(chosen):
        raise AdapterMetaError(f"HF id 형식(<조직>/<이름>)이 아니다: {chosen!r}")
    return chosen


def readme_with_base_model(text: str, base_id: str) -> str:
    """README 머리말(--- … ---)의 `base_model:` 값을 바꾼다. 줄이 없으면 머리말에 더하고, 머리말이 없으면 만든다."""
    match = re.match(r"^---\n(.*?)\n---\n?", text, flags=re.S)
    line = f"base_model: {base_id}"
    if match is None:
        return f"---\n{line}\n---\n{text}"
    header = match.group(1)
    if re.search(r"^base_model:.*$", header, flags=re.M):
        header = re.sub(r"^base_model:.*$", line, header, count=1, flags=re.M)
    else:
        header = f"{header}\n{line}"
    return f"---\n{header}\n---\n{text[match.end() :]}"


def stamp_base_model(adapter_dir: Path, base_id: str) -> None:
    """저장한 어댑터 폴더의 `adapter_config.json`·`README.md`에 HF id를 적는다(README가 없으면 건너뛴다)."""
    config_path = adapter_dir / "adapter_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["base_model_name_or_path"] = base_id
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    readme = adapter_dir / "README.md"
    if readme.exists():
        readme.write_text(readme_with_base_model(readme.read_text(encoding="utf-8"), base_id), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="저장된 어댑터의 베이스 모델 메타데이터를 HF id로 고친다")
    p.add_argument("adapter_dir", type=Path)
    p.add_argument("--base-id", required=True)
    args = p.parse_args(argv)
    try:
        stamp_base_model(args.adapter_dir, resolve_base_id(args.base_id, None, base_is_dir=False))
    except AdapterMetaError as error:
        print(f"점검 실패: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"adapter": str(args.adapter_dir), "base_model": args.base_id}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
