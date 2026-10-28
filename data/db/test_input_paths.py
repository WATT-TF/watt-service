"""EVIDENCE_RESULTS 규칙(input_paths.py) 확인. DB에 연결하지 않는다.

함수 판정과 함께, 실제 unittest 프로세스의 종료코드와 출력 이유를 subprocess로 확인한다.
- 명시한 값이 잘못됐으면(빈 값·공백, 없는 경로, 파일, 필수 파일 누락) 종료코드가 0이 아니고 이유가 나온다
- DB 연결 설정이 없어도 잘못된 명시 경로는 실패한다(test_db_contract)
- 미설정이고 기본 경로에 근거가 없으면 이유를 적고 건너뛴다(종료코드 0)
- 공백이 든 정상 경로, 현재 작업 디렉터리 기준 상대 경로는 쓴다
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from unittest.mock import patch

from input_paths import EVIDENCE_FILES, input_directory

DEFAULT_EVIDENCE = HERE.parent / "evidence" / "results"


def evidence_results(env):
    # Test adapter only: production validation has a single implementation.
    with patch.dict(os.environ, env, clear=True):
        try:
            path, unavailable = input_directory("EVIDENCE_RESULTS", DEFAULT_EVIDENCE, EVIDENCE_FILES)
            return path.absolute(), "EVIDENCE_RESULTS" in env, unavailable
        except ValueError as exc:
            return None, True, str(exc)  # noqa: E402


def make_folder(base, files=EVIDENCE_FILES):
    base.mkdir(parents=True)
    for f in files:
        (base / f).write_text("{}", encoding="utf-8")
    return base


class Resolve(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()  # macOS /var → /private/var 링크를 풀어 cwd 와 비교한다
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_unset_uses_default(self):
        self.assertEqual(evidence_results({}), (DEFAULT_EVIDENCE, False, None))

    def test_valid_folder_with_space(self):
        d = make_folder(self.tmp / "a b" / "근거 결과")
        path, explicit, error = evidence_results({"EVIDENCE_RESULTS": str(d)})
        self.assertEqual((path, explicit, error), (d, True, None))

    def test_old_folder_name_is_allowed_when_valid(self):
        d = make_folder(self.tmp / "EVIDENCE" / "results")
        self.assertIsNone(evidence_results({"EVIDENCE_RESULTS": str(d)})[2])

    def test_relative_path_is_from_cwd(self):
        make_folder(self.tmp / "rel")
        old = os.getcwd()
        self.addCleanup(os.chdir, old)
        os.chdir(self.tmp)
        path, _, error = evidence_results({"EVIDENCE_RESULTS": "rel"})
        self.assertIsNone(error)
        self.assertEqual(path, self.tmp / "rel")
        os.chdir(old)
        self.assertIn(str(Path.cwd()), evidence_results({"EVIDENCE_RESULTS": "rel-none"})[2])

    def test_invalid_values(self):
        (self.tmp / "file.txt").write_text("x", encoding="utf-8")
        make_folder(self.tmp / "lack", EVIDENCE_FILES[:-1])
        cases = {
            "": "empty or whitespace-only",
            "   ": "empty or whitespace-only",
            str(self.tmp / "none"): "not a directory",
            str(self.tmp / "file.txt"): "not a directory",
            str(self.tmp / "lack"): EVIDENCE_FILES[-1],
        }
        for value, text in cases.items():
            with self.subTest(value=value):
                path, explicit, error = evidence_results({"EVIDENCE_RESULTS": value})
                self.assertIsNone(path)
                self.assertTrue(explicit)
                self.assertIn(text, error)


class ProcessExitCode(unittest.TestCase):
    """실제 unittest 프로세스 종료코드와 이유."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        (cls.tmp / "file.txt").write_text("x", encoding="utf-8")
        make_folder(cls.tmp / "lack", EVIDENCE_FILES[1:])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def run_tests(self, pattern, value, start=HERE):
        env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "LOAD_ID", "EVIDENCE_RESULTS")}
        if value is not None:
            env["EVIDENCE_RESULTS"] = value
        p = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", str(start), "-p", pattern, "-v"],
            env=env,
            capture_output=True,
            text=True,
            timeout=600,
        )
        return p.returncode, p.stdout + p.stderr

    def test_explicit_bad_value_fails(self):
        cases = {
            "": "empty or whitespace-only",
            " ": "empty or whitespace-only",
            str(self.tmp / "none"): "not a directory",
            str(self.tmp / "file.txt"): "not a directory",
            str(self.tmp / "lack"): EVIDENCE_FILES[0],
        }
        for pattern in ("test_dataset.py", "test_db_contract.py"):
            for value, text in cases.items():
                with self.subTest(pattern=pattern, value=value):
                    code, out = self.run_tests(pattern, value)
                    self.assertNotEqual(code, 0, out[-2000:])
                    self.assertIn("ValueError", out)
                    self.assertIn(text, out)

    def test_unset_without_default_data_skips_with_reason(self):
        root = self.tmp / "copy"
        (root / "DB").mkdir(parents=True)
        for f in ("etl.py", "mapping.json", "input_paths.py", "test_dataset.py"):
            shutil.copy2(HERE / f, root / "DB" / f)
        code, out = self.run_tests("test_dataset.py", None, root / "DB")
        self.assertEqual(code, 0, out[-2000:])
        self.assertIn("skipped", out)
        self.assertIn("unset variable; default input unavailable", out)


if __name__ == "__main__":
    unittest.main()
