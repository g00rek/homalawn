#!/usr/bin/env python3
"""Usage: gen-prefs-catalog.py lawnchair/  -> writes src/homalawn/prefs_catalog.json"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from homalawn.prefs import catalog_from_sources  # noqa: E402

if len(sys.argv) < 2:
    sys.exit("usage: gen-prefs-catalog.py <lawnchair-dir>")
root = Path(sys.argv[1]) / "lawnchair/src/app/lawnchair"
if not root.is_dir():
    sys.exit(f"gen-prefs-catalog.py: {root} is not a directory")
ds = [p.read_text(encoding="utf-8") for p in sorted((root / "preferences2").glob("*.kt"))]
ds += [p.read_text(encoding="utf-8") for p in sorted((root / "omalawn").rglob("*.kt"))]  # our own settings (patches 0014+)
sh_parts = [(root / "preferences/PreferenceManager.kt").read_text(encoding="utf-8")]
sh_parts += [p.read_text(encoding="utf-8") for p in sorted((root / "omalawn").rglob("*.kt"))]  # our shared settings (0023+)
cat = catalog_from_sources(ds, "\n".join(sh_parts))
out = Path(__file__).resolve().parent.parent / "src/homalawn/prefs_catalog.json"
out.write_text(json.dumps(cat, indent=1, sort_keys=True) + "\n", encoding="utf-8")
print(f"{len(cat)} keys -> {out}")
