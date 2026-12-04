#!/usr/bin/env python3
"""Member 4 - build the ZIP to upload to the course "elaborati" page.

Course rules: one ZIP with the slides (fewer than 10) and the source code,
plus clear instructions to set up the environment and run the code.

What this script does
    1. copies only what the professor needs (code, tests, example data, docs,
       README, requirements) - never results/, caches, virtual envs, .git or
       personal folders;
    2. adds the slides under slides/ and a short HOW_TO_RUN.txt at the root;
    3. warns if a module still runs on a stub or the deck has 10+ slides;
    4. unzips the result into a temporary folder and runs the tests and the
       full demo there, exactly as the professor would (skip with --no-check).

Usage (from the repository root)
    python tools/make_submission.py --slides GridShare100_slides.pdf
    python tools/make_submission.py --slides deck.pptx --out GridShare100.zip
    python tools/make_submission.py --no-slides        # trial build without slides
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from typing import Iterable, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Everything the professor needs; anything else in the repository is left out.
INCLUDE_DIRS = ["gridshare", "tests", "tools", "example_inputs", "example_outputs", "docs"]
INCLUDE_FILES = ["run_demo.py", "requirements.txt", "README.md", "INTEGRATION.md"]
SKIP_DIR_NAMES = {"__pycache__", ".pytest_cache", ".git", ".venv", "venv", "results", "dist"}
SKIP_SUFFIXES = (".pyc", ".pyo")
SLIDE_SUFFIXES = (".pdf", ".pptx")
MAX_SLIDES = 9          # "less than 10 slides"
DEFAULT_OUT = os.path.join("dist", "GridShare100_submission.zip")

HOW_TO_RUN = """GridShare 100 - how to run
==========================

Requirements: Python 3.9 or newer.

1) Set up the environment (from this folder):
     python -m venv .venv
     Windows:      .venv\\Scripts\\activate
     macOS/Linux:  source .venv/bin/activate
     pip install -r requirements.txt

2) Run the simulator (100 prosumers, 24 hourly steps, all four scenarios):
     python run_demo.py --scenario all

   Results are written to results/ and an HTML report (results/report.html)
   opens in the browser. Run "python run_demo.py --help" for all options.

3) Optional - run the automatic tests:
     python -m pytest -q

More details (architecture, blockchain, scenarios): README.md
Slides: slides/
"""


def iter_project_files(root: str = ROOT) -> Iterable[Tuple[str, str]]:
    """Yield (absolute path, path inside the ZIP) for every file to ship."""
    for name in INCLUDE_FILES:
        path = os.path.join(root, name)
        if os.path.isfile(path):
            yield path, name
    for top in INCLUDE_DIRS:
        base = os.path.join(root, top)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIR_NAMES)
            for fn in sorted(filenames):
                if fn.endswith(SKIP_SUFFIXES):
                    continue
                full = os.path.join(dirpath, fn)
                yield full, os.path.relpath(full, root).replace(os.sep, "/")


def count_slides(path: str) -> Optional[int]:
    """Number of slides/pages, or None if it cannot be determined."""
    try:
        if path.lower().endswith(".pptx"):
            with zipfile.ZipFile(path) as z:
                return sum(1 for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n))
        if path.lower().endswith(".pdf"):
            with open(path, "rb") as f:
                data = f.read()
            return len(re.findall(rb"/Type\s*/Page(?!s)", data)) or None
    except (OSError, zipfile.BadZipFile):
        return None
    return None


def stub_modules(root: str = ROOT) -> List[str]:
    """Modules that would still run on a stub (empty list = all real)."""
    sys.path.insert(0, root)
    try:
        from gridshare.simulation import load_modules
        _, _, sources = load_modules()
    finally:
        sys.path.remove(root)
    return sorted(k for k, v in sources.items() if v.startswith("stub"))


def build_zip(out_path: str, slides: Optional[List[str]] = None, root: str = ROOT) -> List[str]:
    """Write the ZIP and return the list of paths stored inside it."""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    names: List[str] = []
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for full, arc in iter_project_files(root):
            z.write(full, arc)
            names.append(arc)
        for s in slides or []:
            arc = "slides/" + os.path.basename(s)
            z.write(s, arc)
            names.append(arc)
        z.writestr("HOW_TO_RUN.txt", HOW_TO_RUN)
        names.append("HOW_TO_RUN.txt")
    return names


def check_zip(zip_path: str, run_tests: bool = True) -> Tuple[bool, str]:
    """Unzip into a temp folder and run the tests and the demo there."""
    with tempfile.TemporaryDirectory(prefix="gridshare_check_") as tmp:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(tmp)
        env = dict(os.environ, CI="true")          # never open a browser
        steps = []
        if run_tests:
            steps.append(("tests", [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]))
        steps.append(("demo", [sys.executable, "run_demo.py", "--scenario", "all", "--quiet",
                               "--no-open", "--out", os.path.join(tmp, "results")]))
        log = []
        for label, cmd in steps:
            p = subprocess.run(cmd, cwd=tmp, env=env, capture_output=True, text=True)
            tail = (p.stdout + p.stderr).strip().splitlines()[-3:]
            log.append(f"[{label}] exit {p.returncode}: " + " | ".join(tail))
            if p.returncode != 0:
                return False, "\n".join(log)
        return True, "\n".join(log)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the GridShare 100 submission ZIP")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--slides", nargs="+", metavar="FILE", help="slide deck(s), .pdf or .pptx")
    g.add_argument("--no-slides", action="store_true", help="trial build without slides")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"output ZIP (default {DEFAULT_OUT})")
    ap.add_argument("--no-check", action="store_true", help="do not test the unzipped copy")
    args = ap.parse_args(argv)

    warnings: List[str] = []
    slides = args.slides or []
    for s in slides:
        if not os.path.isfile(s):
            ap.error(f"slides file not found: {s}")
        if not s.lower().endswith(SLIDE_SUFFIXES):
            ap.error(f"slides must be .pdf or .pptx: {s}")
        n = count_slides(s)
        if n is not None and n > MAX_SLIDES:
            warnings.append(f"{os.path.basename(s)} has {n} slides: the course asks for fewer than 10")
    if args.no_slides:
        warnings.append("no slides included (trial build) - add --slides before the real submission")
    stubs = stub_modules()
    if stubs:
        warnings.append("still running on stubs: " + ", ".join(stubs)
                        + " - the real modules of these members are not merged yet")

    names = build_zip(args.out, slides)
    size_kb = os.path.getsize(args.out) / 1024
    print(f"ZIP written: {args.out} ({len(names)} files, {size_kb:.0f} KB)")

    ok = True
    if not args.no_check:
        print("checking the unzipped copy (tests + full demo), this takes a few seconds...")
        ok, log = check_zip(args.out)
        print(log)
        print("CHECK PASSED: the ZIP runs from scratch" if ok else "CHECK FAILED: do not submit this ZIP")
    for w in warnings:
        print("WARNING:", w)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
