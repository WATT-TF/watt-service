"""홈 요약 PG16 시험 공용: 제공 02·03 CSV에서 기대 카드를 따로 만들어 응답과 맞춘다(표준 라이브러리만).

test_replay_home_db.py(리플레이)·test_db_home_summary_load.py(비상 경로)가 같이 쓴다. 기대값을 적어 두지 않고
매번 CSV에서 다시 계산한다(공개 질문 값을 테스트에 고정하지 않는다).
"""

import csv
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

WEATHER = {
    "avg_temp_c": "평균기온_C",
    "max_temp_c": "최고기온_C",
    "min_temp_c": "최저기온_C",
    "rain_mm": "강수량_mm",
    "sunshine_hr": "일조합_hr",
    "irradiance_mj": "일사합_MJm2",
}


def _rows(folder, prefix):
    path = next(Path(folder).glob(f"{prefix}_*.csv"))
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {row["일자"]: row for row in csv.DictReader(handle)}


def _num(text):
    text = (text or "").strip()
    return float(Decimal(text)) if text else None


def check_smp(test, card, folder, day: date):
    """SMP 카드 = 03 그날 행(주간평균·KPX·시간별 24개·최고·최저 동률 전부·전날 대비)."""
    smp = _rows(folder, "03")
    row = smp[day.isoformat()]
    hourly = [(h, Decimal(row[f"{h:02}시"])) for h in range(1, 25)]
    values = [v for _, v in hourly]
    test.assertEqual(card["status"], "ok")
    test.assertEqual(card["weekday_avg"]["value"], _num(row["SMP_주간평균_07to18"]))
    test.assertEqual(card["kpx_weighted"]["value"], _num(row["SMP_일가중평균_KPX"]))
    test.assertEqual(card["hourly"], [{"hour": h, "value": float(v)} for h, v in hourly])
    test.assertEqual(card["max"], {"value": float(max(values)), "hours": [h for h, v in hourly if v == max(values)]})
    test.assertEqual(card["min"], {"value": float(min(values)), "hours": [h for h, v in hourly if v == min(values)]})
    test.assertEqual(card["max"]["value"], _num(row["SMP_최대"]))
    prev = smp.get((day - timedelta(days=1)).isoformat())
    if prev is None:
        test.assertIsNone(card["prev"])
    else:
        diff = Decimal(row["SMP_주간평균_07to18"]) - Decimal(prev["SMP_주간평균_07to18"])
        test.assertEqual(card["prev"]["diff"], float(diff))


def check_weather(test, card, folder, day: date):
    """기상 카드 = 02 그날 행. 빈 값은 None + 사유(0으로 채우지 않음)."""
    row = _rows(folder, "02")[day.isoformat()]
    test.assertEqual(card["status"], "ok")
    for key, column in WEATHER.items():
        with test.subTest(field=key):
            test.assertEqual(card["fields"][key]["value"], _num(row[column]))
            test.assertEqual(card["fields"][key]["reason"] is None, _num(row[column]) is not None)
