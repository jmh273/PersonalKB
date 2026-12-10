"""依格式把位元組抽成 `ExtractedDoc`(design D5):匯入、更新、檢視頁、切段共用的分派點。"""

from app.services.documents.extract_docx import extract_docx
from app.services.documents.extract_pdf import extract_pdf
from app.services.documents.extract_text import extract_text
from app.services.documents.model import DocType, ExtractedDoc


def extract_document(data: bytes, doc_type: DocType) -> ExtractedDoc:
    """抽不出文字 → ExtractError(`reason` 是給使用者看的原因)。"""
    if doc_type == "pdf":
        return extract_pdf(data)
    if doc_type == "docx":
        return extract_docx(data)
    return extract_text(data, doc_type)
