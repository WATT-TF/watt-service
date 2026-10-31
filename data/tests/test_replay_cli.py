"""replay/cli.py: 접속 주소 없음·인자 오류 종료코드 (DB 없이). 진행 결과는 data/db/test_replay_db.py."""

from __future__ import annotations

import pytest

from watt_data.replay import cli


def test_missing_url_is_state_error(monkeypatch, capsys):
    monkeypatch.delenv(cli.ENV_URL, raising=False)
    assert cli.main(["status"]) == cli.EXIT_STATE
    assert cli.ENV_URL in capsys.readouterr().err


@pytest.mark.parametrize("argv", [[], ["advance"], ["advance", "--to", "2024-13-01"], ["reset", "--start", "어제"]])
def test_bad_arguments(argv):
    with pytest.raises(SystemExit) as raised:
        cli.main(argv)
    assert raised.value.code == 2
