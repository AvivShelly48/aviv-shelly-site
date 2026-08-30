# -*- coding: utf-8 -*-
"""‏בונה את כל הפרטים שבתיקייה ``details/`` אל ``out/``.

    python3 tools/details/build.py                      # ‏הכול, בקנה המידה שנקבע בפרט
    python3 tools/details/build.py balcony              # ‏רק פרטים ששמם מכיל "balcony"
    python3 tools/details/build.py --scale 5,10         # ‏אותו פרט בכמה קני מידה
"""

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "details")
OUT = os.path.join(HERE, "out")


def _load(path):
    spec = importlib.util.spec_from_file_location(
        "detail_" + os.path.splitext(os.path.basename(path))[0], path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv):
    scales, filters = None, []
    i = 0
    while i < len(argv):
        if argv[i] == "--scale":
            i += 1
            scales = [int(v) for v in argv[i].replace(" ", "").split(",") if v]
        else:
            filters.append(argv[i])
        i += 1

    sys.path.insert(0, HERE)
    os.makedirs(OUT, exist_ok=True)
    names = sorted(f for f in os.listdir(SRC)
                   if f.endswith(".py") and not f.startswith("_"))
    if filters:
        names = [n for n in names if any(f in n for f in filters)]
    if not names:
        print("‏לא נמצאו פרטים תואמים.")
        return 1

    for name in names:
        mod = _load(os.path.join(SRC, name))
        base = os.path.splitext(name)[0]
        for sc in (scales or [None]):
            detail = mod.build() if sc is None else mod.build(scale=sc)
            stem = os.path.join(OUT, f"{detail.number}_{base}_1-{detail.scale}")
            paths = detail.save(stem)
            sheet = detail.sheet_name or "‏גיליון לא תקני"
            print(f"  1:{detail.scale} · {sheet}")
            for p in paths:
                print(f"      {os.path.relpath(p, os.getcwd())}  "
                      f"({os.path.getsize(p) // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
