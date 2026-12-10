"""嵌入文字與雜湊(純函式,design D4)。

文件前綴把 ReplyMocs 的 `title: none` 換成「分類名 / 項目標題」,以滿足「帶分類與標題前綴」的裁定。
🟡 前綴樣式是否為 `gemini-embedding-2` 的建議格式沒有查證 Google 文件,只是沿用 ReplyMocs 的實作紀錄。
雜湊的是**嵌入文字(含前綴)**:移動項目、改標題、分類改名都會讓雜湊不同,不必另外追蹤前綴變更。
"""

import hashlib


def document_text(category_name: str, item_title: str, segment_text: str) -> str:
    return f"title: {category_name} / {item_title} | text: {segment_text}"


def query_text(question: str) -> str:
    return f"task: search result | query: {question}"


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
