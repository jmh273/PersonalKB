"""排隊中或辨識中的項目(行程內)。沒有任何相依:辨識工作寫、索引工作讀,兩個工作模組不必互相匯入。"""

_items: set[int] = set()


def add(item_id: int) -> None:
    _items.add(item_id)


def discard(item_id: int) -> None:
    _items.discard(item_id)


def snapshot() -> set[int]:
    return set(_items)


def clear() -> None:
    _items.clear()
