"""知識庫變更作業的行程內鎖(design D5):匯入、更新、移動、刪除、分類增改刪串行化。

每個事件迴圈各一把:測試每個案例可能是不同的迴圈,跨迴圈共用同一把 asyncio.Lock 會在有競爭時出錯。
"""

import asyncio
from weakref import WeakKeyDictionary

_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = WeakKeyDictionary()


def kb_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _locks[loop] = lock
    return lock
