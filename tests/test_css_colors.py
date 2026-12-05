"""Color-budget parser and CLI regression; synthetic CSS only."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL=Path(__file__).resolve().parents[1]/"tools/check_css_colors.py"
spec=importlib.util.spec_from_file_location("css_colors",TOOL)
colors=importlib.util.module_from_spec(spec)
spec.loader.exec_module(colors)

class ColorBudget(unittest.TestCase):
    def test_tokens_comments_urls_and_color_spellings(self):
        css = """/* #fff */ :root {--color-primary:#1D4ED8;}
        .x {color: red; background:rgb(1 2 3 / 5%); border-color:var(--border);
        content:'white'; background-image:url(test.svg#abc); outline-color:oklch(20% .1 30);}"""
        rows=colors.inspect_css(css,"sample.css")
        self.assertEqual([r["kind"] for r in rows],["token","page","page","page"])
        self.assertEqual([r["color"] for r in rows],["#1D4ED8","red","rgb(1 2 3 / 5%)","oklch(20% .1 30)"])

    def test_budget_rejects_increase_and_allows_unchanged_or_reduced(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"page.css"
            for count in (59,60,61):
                with self.subTest(count=count):
                    path.write_text("\n".join(f".x{i} {{color:#fff;}}" for i in range(count)),encoding="utf-8")
                    proc=subprocess.run([sys.executable,str(TOOL),"--directory",tmp],capture_output=True,text=True,encoding="utf-8")
                    self.assertEqual(proc.returncode,0 if count<=60 else 1)
                    self.assertEqual(json.loads(proc.stdout)["page"],count)
