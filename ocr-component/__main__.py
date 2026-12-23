"""`pkb-ocr` 的進入點。"""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()  # 🔴 MUST 是這個區塊的第一個敘述(打包版的子行程)
    from pkb_ocr.server import main

    raise SystemExit(main(sys.argv[1:]))
