from tapo_c200 import selftest


def test_self_test_passes_and_writes_a_report(tmp_path, qapp, monkeypatch):
    report = tmp_path / "report.txt"
    monkeypatch.setattr(selftest, "QApplication", lambda _argv: qapp)  # reuse the session's app
    code = selftest.run(str(report))
    text = report.read_text(encoding="utf-8")
    assert code == 0, text
    assert text.splitlines()[-1] == "SELF-TEST PASSED"
    assert "[ok] ffmpeg bsfs" in text
