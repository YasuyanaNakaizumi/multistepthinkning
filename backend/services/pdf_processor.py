import fitz  # PyMuPDF
import io
from PIL import Image
from typing import List, Dict, Tuple, Optional
from config import config

try:
    import pymupdf4llm
except Exception:
    pymupdf4llm = None

class PDFProcessor:
    def __init__(self):
        self.dpi = config.IMAGE_DPI

    def get_page_count(self, pdf_path: str) -> int:
        doc = fitz.open(pdf_path)
        try:
            return int(len(doc))
        finally:
            doc.close()

    def _combine_images_grid(self, images: List[Image.Image]) -> Image.Image:
        n = len(images)
        if n <= 0:
            return Image.new("RGB", (1, 1), "white")
        if n == 1:
            return images[0]

        if n <= 2:
            cols = 1
        elif n <= 4:
            cols = 2
        elif n <= 9:
            cols = 3
        else:
            cols = 4

        rows = (n + cols - 1) // cols
        pad = 10

        max_w = max(img.width for img in images)
        max_h = max(img.height for img in images)

        canvas_w = cols * max_w + (cols + 1) * pad
        canvas_h = rows * max_h + (rows + 1) * pad

        combined = Image.new("RGB", (canvas_w, canvas_h), "white")

        for i, img in enumerate(images):
            r = i // cols
            c = i % cols
            x0 = pad + c * (max_w + pad)
            y0 = pad + r * (max_h + pad)
            x = x0 + (max_w - img.width) // 2
            y = y0 + (max_h - img.height) // 2
            combined.paste(img, (x, y))

        return combined
    
    def get_bookmarks(self, pdf_path: str) -> List[Dict]:
        """
        PDFから栞（ブックマーク）を取得
        0ページの栞は無視
        """
        doc = fitz.open(pdf_path)
        toc = doc.get_toc()  # [[level, title, page], ...]
        
        bookmarks = []
        for i, item in enumerate(toc):
            level, title, page = item
            if page <= 0:  # 0ページの栞は無視
                continue
            
            # 次の栞のページを取得（終了ページの計算用）
            end_page = len(doc)
            for j in range(i + 1, len(toc)):
                next_page = toc[j][2]
                if next_page > 0:
                    end_page = max(page, next_page - 1)
                    break
            
            bookmarks.append({
                "level": level,
                "title": title,
                "page_start": page,
                "page_end": end_page
            })
        
        doc.close()
        return bookmarks
    
    def extract_text_from_pages(self, pdf_path: str, page_start: int, page_end: int) -> str:
        """指定ページ範囲のテキストを抽出"""
        # Prefer PyMuPDF4LLM (markdown-oriented extraction). Fallback to plain PyMuPDF text.
        if pymupdf4llm is not None:
            try:
                doc = fitz.open(pdf_path)
                try:
                    last = min(int(page_end), int(len(doc)))
                finally:
                    doc.close()

                # pymupdf4llm expects 0-based page numbers.
                pages = list(range(max(0, int(page_start) - 1), max(0, last)))
                md = pymupdf4llm.to_markdown(pdf_path, pages=pages)
                if isinstance(md, str):
                    return md
            except Exception as e:
                print(f"    pymupdf4llm text extract failed -> fallback: {type(e).__name__}: {e}")

        doc = fitz.open(pdf_path)
        text_parts = []

        # ページ番号は1-indexed、fitz.open()は0-indexed
        for page_num in range(page_start - 1, min(page_end, len(doc))):
            page = doc[page_num]
            text_parts.append(page.get_text())

        doc.close()
        return "\n".join(text_parts)
    
    def extract_bookmark_pdf(self, pdf_path: str, page_start: int, page_end: int) -> bytes:
        """栞の範囲をPDFとして抽出"""
        doc = fitz.open(pdf_path)
        new_doc = fitz.open()
        
        # ページ番号は1-indexed
        for page_num in range(page_start - 1, min(page_end, len(doc))):
            new_doc.insert_pdf(doc, from_page=page_num, to_page=page_num)
        
        pdf_bytes = new_doc.tobytes()
        new_doc.close()
        doc.close()
        
        return pdf_bytes
    
    def pages_to_single_image(self, pdf_path: str, page_start: int, page_end: int) -> bytes:
        """
        指定ページ範囲を1枚の縦長画像に変換
        """
        doc = fitz.open(pdf_path)
        images = []
        total_pages = max(0, min(page_end, len(doc)) - (page_start - 1))
        print(f"    画像化開始: pages {page_start}-{min(page_end, len(doc))} ({total_pages}ページ), dpi={self.dpi}")
        
        # 各ページを画像に変換
        for idx, page_num in enumerate(range(page_start - 1, min(page_end, len(doc))), start=1):
            page = doc[page_num]
            # DPIに基づいてズーム倍率を計算
            zoom = self.dpi / 72
            mat = fitz.Matrix(zoom, zoom)
            pix = page.get_pixmap(matrix=mat)
            print(f"      ページ画像生成: {idx}/{total_pages} (page={page_num+1}) size={pix.width}x{pix.height}")
            
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            images.append(img)
        
        doc.close()
        
        if not images:
            return b""
        
        combined_image = self._combine_images_grid(images)
        print(f"    画像結合: size={combined_image.width}x{combined_image.height}, pages={len(images)}")
        
        # JPEGとして保存
        print("    JPEGエンコード中...")
        # Pillow/JPEG の上限(約 65500px)を超えると保存に失敗するため縮小する
        max_dim_limit = 65000
        max_dim = max(combined_image.width, combined_image.height)
        if max_dim > max_dim_limit:
            scale = max_dim_limit / float(max_dim)
            new_w = max(1, int(combined_image.width * scale))
            new_h = max(1, int(combined_image.height * scale))
            print(f"    画像サイズ上限超過のため縮小: {combined_image.width}x{combined_image.height} -> {new_w}x{new_h}")
            combined_image = combined_image.resize((new_w, new_h), resample=Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        combined_image.save(buffer, format="JPEG", quality=85)
        buffer.seek(0)
        
        return buffer.getvalue()
    
    def pdf_bytes_to_single_image(self, pdf_bytes: bytes) -> bytes:
        """PDFバイトデータを1枚の縦長画像に変換"""
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        images = []
        
        for page_num in range(len(doc)):
            page = doc[page_num]
            zoom = self.dpi / 72
            mat = fitz.Matrix(zoom, zoom)
            pix = page.get_pixmap(matrix=mat)
            
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            images.append(img)
        
        doc.close()
        
        if not images:
            return b""
        
        combined_image = self._combine_images_grid(images)
        
        max_dim_limit = 65000
        max_dim = max(combined_image.width, combined_image.height)
        if max_dim > max_dim_limit:
            scale = max_dim_limit / float(max_dim)
            new_w = max(1, int(combined_image.width * scale))
            new_h = max(1, int(combined_image.height * scale))
            combined_image = combined_image.resize((new_w, new_h), resample=Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        combined_image.save(buffer, format="JPEG", quality=85)
        buffer.seek(0)
        
        return buffer.getvalue()
    
    def process_pdf(self, pdf_path: str) -> List[Dict]:
        """
        PDFを処理して栞ごとのデータを返す
        """
        bookmarks = self.get_bookmarks(pdf_path)
        results = []
        
        for bookmark in bookmarks:
            title = bookmark["title"]
            page_start = bookmark["page_start"]
            page_end = bookmark["page_end"]
            print(f"  栞処理開始: {title} (pages {page_start}-{page_end})")
            
            # テキスト抽出
            print("    テキスト抽出中...")
            text_content = self.extract_text_from_pages(pdf_path, page_start, page_end)
            print(f"    テキスト抽出完了: {len(text_content)} chars")
            
            # PDF抽出
            print("    PDF抽出中...")
            pdf_bytes = self.extract_bookmark_pdf(pdf_path, page_start, page_end)
            print(f"    PDF抽出完了: {len(pdf_bytes)} bytes")
            
            # 画像変換
            print("    画像変換中...")
            image_bytes = self.pages_to_single_image(pdf_path, page_start, page_end)
            print(f"    画像変換完了: {len(image_bytes)} bytes")
            
            results.append({
                "title": title,
                "page_start": page_start,
                "page_end": page_end,
                "text_content": text_content,
                "pdf_bytes": pdf_bytes,
                "image_bytes": image_bytes
            })
        
        return results
