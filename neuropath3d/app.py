"""실행: python -m neuropath3d.app [케이스명] [--screenshot 파일.png]"""
import sys
from pathlib import Path
from .case import load_case
from .viewer import Scene

DEFAULT_CASE = "BraTS-GLI-02773-100"


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    shot = None
    if "--screenshot" in a:
        i = a.index("--screenshot"); shot = a[i + 1]; del a[i:i + 2]
    case = load_case(a[0] if a else DEFAULT_CASE)
    sc = Scene(case, off_screen=shot is not None)
    sc.screenshot(shot) if shot else sc.show_window()


if __name__ == "__main__":
    main()
