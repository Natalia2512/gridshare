"""Member 4 - tests for the submission ZIP builder."""
import os
import sys
import zipfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import make_submission as MS  # noqa: E402


def fake_pptx(path, n_slides):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        for i in range(1, n_slides + 1):
            z.writestr(f"ppt/slides/slide{i}.xml", "<p:sld/>")
    return str(path)


def test_zip_contains_only_what_is_needed(tmp_path):
    out = tmp_path / "sub.zip"
    names = MS.build_zip(str(out), [fake_pptx(tmp_path / "deck.pptx", 8)])
    assert "run_demo.py" in names and "README.md" in names and "requirements.txt" in names
    assert "HOW_TO_RUN.txt" in names and "slides/deck.pptx" in names
    assert any(n.startswith("gridshare/blockchain.py") for n in names)
    assert any(n.startswith("tests/") for n in names)
    for n in names:
        assert "__pycache__" not in n and not n.endswith(".pyc")
        assert not n.startswith(("results/", ".git/", "dist/", "Member", ".venv/"))
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        assert sorted(z.namelist()) == sorted(names)


def test_slide_counting(tmp_path):
    assert MS.count_slides(fake_pptx(tmp_path / "a.pptx", 9)) == 9
    assert MS.count_slides(fake_pptx(tmp_path / "b.pptx", 12)) == 12
    pdf = tmp_path / "c.pdf"
    pdf.write_bytes(b"%PDF-1.4 /Type /Pages /Type /Page /Type /Page /Type/Page")
    assert MS.count_slides(str(pdf)) == 3


def test_cli_warns_about_too_many_slides_and_stubs(tmp_path, capsys):
    deck = fake_pptx(tmp_path / "deck.pptx", 12)
    rc = MS.main(["--slides", deck, "--out", str(tmp_path / "s.zip"), "--no-check"])
    out = capsys.readouterr().out
    assert rc == 0 and "12 slides" in out and "ZIP written" in out


def test_cli_requires_slides_choice(tmp_path):
    with pytest.raises(SystemExit):
        MS.main(["--out", str(tmp_path / "s.zip")])
    with pytest.raises(SystemExit):
        MS.main(["--slides", str(tmp_path / "missing.pdf"), "--out", str(tmp_path / "s.zip")])


def test_unzipped_copy_runs_the_demo(tmp_path):
    out = tmp_path / "s.zip"
    MS.build_zip(str(out), [])
    ok, log = MS.check_zip(str(out), run_tests=False)   # full test run is covered by CI itself
    assert ok, log
