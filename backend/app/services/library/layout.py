"""知識庫內的檔案配置:`<知識庫位置>\\<分類名稱>\\<標題><角色後綴>`。只讀(不寫檔)。"""

import os
from pathlib import Path

from app.services.library.kb_location import kb_root
from app.services.library.names import name_key
from app.services.library.roles import ALL_ROLE_SUFFIX, PKB_TMP_SUFFIX, title_of_file


def category_dir(category_name: str) -> Path:
    return kb_root() / category_name


def item_file_path(category_name: str, title: str, role: str) -> Path:
    return category_dir(category_name) / (title + ALL_ROLE_SUFFIX[role])


GRAPH_FILE_NAME = ".pkb-graph.json"


def graph_file_path(category_name: str) -> Path:
    """分類的概念圖檔:`<知識庫位置>\\<分類名稱>\\.pkb-graph.json`(design D1;以 `.` 開頭,不會與任何項目的檔名相撞)。"""
    return category_dir(category_name) / GRAPH_FILE_NAME


def temp_path(path: Path) -> Path:
    return path.with_name(path.name + PKB_TMP_SUFFIX)


def titles_in_folder(folder: Path) -> set[str]:
    """資料夾內已被占用的標題(casefold):任何角色檔或其暫存檔的前綴。資料夾不存在 → 空集合。"""
    if not folder.is_dir():
        return set()
    keys: set[str] = set()
    for entry in os.scandir(folder):
        title = title_of_file(entry.name)
        if title is not None:
            keys.add(name_key(title))
    return keys
