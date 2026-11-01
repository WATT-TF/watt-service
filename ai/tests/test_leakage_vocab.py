"""데이터 사전 어휘: 열 이름만(값 행 제외), 선언 enum, 기간 단위. 합성 CSV를 쓴다."""

from watt_ai.eval.leakage_vocab import PERIOD_UNITS, data_dictionary_sources


def test_sources_take_header_row_only_and_enum_values(tmp_path):
    files = {}
    for prefix in ("00", "01", "02", "03", "04"):
        path = tmp_path / f"{prefix}.csv"
        path.write_text(f"﻿열가{prefix},열나\n값행단어,1\n", encoding="utf-8")
        files[prefix] = path
    declarations = [{"function": {"parameters": {"properties": {"m": {"enum": ["지표가", "지표나"]}}}}}]

    sources = data_dictionary_sources(files, declarations)

    assert "값행단어" in sources["00_master"]  # 00 마스터는 기존처럼 전체
    assert sources["02_columns"] == "열가02,열나"
    assert all("값행단어" not in sources[f"{p}_columns"] for p in ("01", "02", "03", "04"))
    assert sources["tool_enums"] == "지표가 지표나"
    assert all(unit in sources["period_units"] for unit in PERIOD_UNITS)


def test_missing_files_give_empty_sources(tmp_path):
    sources = data_dictionary_sources({}, [])
    assert sources["00_master"] == "" and sources["01_columns"] == "" and sources["tool_enums"] == ""
