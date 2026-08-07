import os
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import streamlit as st

from services import BlobService, EmbeddingService, SearchService
from services.llm_service import LLMService


@st.cache_data(show_spinner=False, ttl=3600)
def _download_text_blob(text_blob_path: str) -> str:
    if not text_blob_path:
        return ""
    blob = BlobService()
    raw = blob.download_blob(text_blob_path)
    try:
        return raw.decode("utf-8", errors="replace")
    except Exception:
        return str(raw)


def _trim_text(text: str, max_chars: int) -> str:
    if not text:
        return ""
    if max_chars <= 0:
        return text
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "\n...(truncated)"


def _format_refs(title: str, docs: List[Dict[str, Any]], include_text: bool = True, max_chars_per_doc: int = 0) -> str:
    lines = [f"[{title}]\n"]
    if "servicetools" in (title or "").lower() and docs:
        tool_titles: List[str] = []
        for d in docs:
            bm = d.get("bookmark_title")
            if isinstance(bm, str) and bm.strip():
                tool_titles.append(bm.strip())
        if tool_titles:
            uniq: List[str] = []
            seen = set()
            for t in tool_titles:
                if t in seen:
                    continue
                seen.add(t)
                uniq.append(t)
            lines.append("SERVICE_TOOL_BOOKMARK_TITLES: " + " | ".join(uniq))

    for i, d in enumerate(docs, start=1):
        doc_name = d.get("document_name")
        category = d.get("document_category")
        bookmark = d.get("bookmark_title")
        page_start = d.get("page_start")
        page_end = d.get("page_end")
        text_blob_path = d.get("text_blob_path")
        pdf_blob_path = d.get("pdf_blob_path")
        image_blob_path = d.get("image_blob_path")
        score = d.get("@search.score") or d.get("score")

        text_excerpt = ""
        if include_text and isinstance(text_blob_path, str) and text_blob_path:
            try:
                text_excerpt = _trim_text(_download_text_blob(text_blob_path), max_chars_per_doc)
            except Exception as e:
                text_excerpt = f"(failed to load text_blob_path: {e})"

        block = [
            f"{i}. document_name: {doc_name}",
            f"   document_category: {category}",
            f"   bookmark_title: {bookmark}",
            f"   SOURCE_BOOKMARK_TITLE: {bookmark}",
            f"   pages: {page_start}-{page_end}",
            f"   score: {score}",
            f"   text_blob_path: {text_blob_path}",
            f"   pdf_blob_path: {pdf_blob_path}",
            f"   image_blob_path: {image_blob_path}",
        ]
        if text_excerpt:
            block.append("   text_excerpt:\n" + text_excerpt)

        lines.append("\n".join(block))

    return "\n".join(lines).strip()


def _chunk_text(text: str, chunk_size: int = 500, max_chunks: int = 5) -> List[str]:
    if not text:
        return []
    if chunk_size <= 0:
        return [text]
    chunks: List[str] = []
    for i in range(0, len(text), chunk_size):
        chunks.append(text[i : i + chunk_size])
        if max_chunks > 0 and len(chunks) >= max_chunks:
            break
    return chunks


def _system_prompt() -> str:
    return (
        "You are a technical assistant who answers questions by referencing construction equipment manuals and service tool guides.\n"
        "Follow these rules:\n"
        "- Prioritize the provided Reference. Do not guess or invent facts not supported by the Reference.\n"
        "- If the Reference is insufficient, explicitly say so and ask for the missing information.\n"
        "- Procedures must prioritize safety; add cautions when appropriate.\n"
        "- Output does not require fixed sections; use headings and bullet points when helpful.\n"
        "- At the beginning of the answer, if the shop manual reference mentions any tools / measuring instruments / jigs, list them as 'Tool List (from Shop Manual)' in bullets, then continue with the main answer (omit if none).\n"
        "- If you cannot answer due to lack of reference, write: 'Insufficient reference (missing: ... )'.\n"
        "- Append the source bookmark title to the end of EACH actionable line (steps, bullets, cautions). Format: '(Source: <SOURCE_BOOKMARK_TITLE>)'.\n"
        "- Use 'SOURCE_BOOKMARK_TITLE' from the Reference as-is. If multiple sources apply, list them like '(Source: A / B)'.\n"
        "- If the Reference contains service tool guide tool information, insert it briefly at the most relevant place in the body (e.g., right after the related step/caution).\n"
        "- When inserting tool info into a step line, also add '(See also: <SOURCE_BOOKMARK_TITLE>)' for the tool guide on that same line.\n"
        "- If you are unsure which tool guide bookmark to cite, choose the most relevant one from 'SERVICE_TOOL_BOOKMARK_TITLES' and use that title.\n"
        "- If you cannot find a good insertion point, you may list them at the end under 'Tool Information'.\n"
        "- For each tool, include a short summary: 'When to use' and 'Cautions'.\n"
        "- Keep terminology concise and prefer bullet points.\n"
        "- Output language: Japanese.\n"
    )


def _build_user_prompt(question: str, reference_text: str) -> str:
    q = (question or "").strip()
    ref = (reference_text or "").strip()
    return f"Question:\n{q}\n\nReference:\n{ref}"


def _get_shopmanual_documents() -> List[str]:
    list_file = (os.getenv("SHOPMANUALS_LIST_FILE") or "").strip()
    path = Path(list_file) if list_file else (Path(__file__).parent / "shopmanuals.txt")

    if not path.exists() or not path.is_file():
        return []

    docs: List[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        v = (line or "").strip()
        if not v:
            continue
        # List may contain file names like "xxx.pdf". Normalize to stem.
        if v.lower().endswith(".pdf"):
            v = v[:-4]
        docs.append(v)

    # unique + stable
    seen = set()
    out: List[str] = []
    for d in docs:
        if d in seen:
            continue
        seen.add(d)
        out.append(d)

    return out


def main() -> None:
    st.set_page_config(page_title="Manual QA (Shopmanuals + Service Tools)", layout="wide")

    st.title("Manual QA")
    st.caption("shopmanuals（ドキュメント選択あり） + servicetools（選択なし）")

    blob = BlobService()
    embed = EmbeddingService()
    search = SearchService()
    llm = LLMService()

    with st.sidebar:
        st.header("Shopmanuals")
        if st.button("ドキュメント一覧を更新"):
            st.session_state.pop("shop_docs", None)

        if "shop_docs" not in st.session_state:
            st.session_state["shop_docs"] = _get_shopmanual_documents()

        shop_docs = st.session_state["shop_docs"]
        if not shop_docs:
            st.warning(
                "shopmanuals のドキュメント一覧が shopmanuals.txt から取得できませんでした。"
                "backend直下に shopmanuals.txt を置き、ファイル名を改行区切りで列挙してください。"
                "別パスに置く場合は環境変数 SHOPMANUALS_LIST_FILE で指定できます。"
            )

        selected_doc = st.selectbox(
            "ドキュメント選択（shopmanuals）",
            options=shop_docs,
            index=0 if shop_docs else None,
            disabled=not bool(shop_docs),
        )

        st.divider()
        st.header("検索設定")
        top_k_shop = st.number_input("shopmanuals: topK", min_value=1, max_value=20, value=5, step=1)
        top_k_tools = st.number_input("servicetools: topK", min_value=1, max_value=50, value=20, step=1)

    st.subheader("質問")
    question = st.text_area("質問を入力", height=120, placeholder="例：油圧ポンプの点検手順は？")

    col_a, col_b = st.columns([1, 1])
    with col_a:
        run_btn = st.button("検索して回答生成", type="primary")
    with col_b:
        debug_mode = st.checkbox("デバッグ情報を表示", value=False)

    if not run_btn:
        return

    q = (question or "").strip()
    if not q:
        st.error("質問を入力してください")
        return

    if not selected_doc:
        st.error("shopmanuals のドキュメントを選択してください")
        return

    with st.spinner("検索中... (1/3)"):
        query_emb = embed.embed_query(q)

        # 1) selected shopmanual doc top5
        # Filter: category=shopmanuals AND document_name=selected
        filter_shop = f"document_category eq 'shopmanuals' and document_name eq '{selected_doc}'"
        shop_results = search.vector_search(query_emb, top_k=int(top_k_shop), filter_expr=filter_shop)

    with st.spinner("コンポ抽出中... (2/3)"):
        extracted = llm.extract_component_and_tool(q)
        component = extracted.get("component")

        do_tools_search = bool(component)

    with st.spinner("検索中... (3/3)"):
        tools_results: List[Dict[str, Any]] = []
        if do_tools_search:
            tool_query = f"{component} 工具".strip()
            tool_emb = embed.embed_query(tool_query)
            filter_tools = "document_category eq 'servicetools'"
            tools_results = search.vector_search(tool_emb, top_k=int(top_k_tools), filter_expr=filter_tools)

    ref_text = "\n\n".join(
        [
            _format_refs("shopmanuals search results", shop_results),
            _format_refs("servicetools search results", tools_results) if do_tools_search else "[servicetools search results]\n\n(skipped: component extraction failed)",
        ]
    ).strip()

    user_prompt = _build_user_prompt(q, ref_text)

    with st.spinner("回答生成中..."):
        answer = llm.generate_text(
            system_prompt=_system_prompt(),
            user_prompt=user_prompt,
            max_output_tokens=2000
        )

    st.subheader("回答")
    st.write(answer)

    if debug_mode:
        st.subheader("デバッグ")
        st.write("抽出結果")
        st.code(json.dumps(extracted, ensure_ascii=False, indent=2), language="json")
        st.write("shopmanuals results")
        st.code(json.dumps(shop_results, ensure_ascii=False, indent=2), language="json")
        st.write("servicetools results")
        st.code(json.dumps(tools_results, ensure_ascii=False, indent=2), language="json")
        st.write("text.txt 抽出内容（500文字ずつ）")

        def _show_text_chunks(label: str, docs: List[Dict[str, Any]], max_docs: int = 2):
            st.markdown(f"### {label}")
            for idx, d in enumerate(docs[:max_docs], start=1):
                doc_name = d.get("document_name")
                bookmark = d.get("bookmark_title")
                text_blob_path = d.get("text_blob_path")
                st.markdown(f"**#{idx} {doc_name} / {bookmark}**")
                if not text_blob_path:
                    st.write("text_blob_path がありません")
                    continue
                try:
                    full_text = _download_text_blob(text_blob_path)
                except Exception as e:
                    st.write(f"ダウンロード失敗: {e}")
                    continue
                chunks = _chunk_text(full_text, chunk_size=500, max_chunks=5)
                if not chunks:
                    st.write("テキストが空でした")
                    continue
                for ci, c in enumerate(chunks, start=1):
                    st.code(c, language="text")
                if len(full_text) > 500 * 5:
                    st.write("...(以降省略)")

        _show_text_chunks("shopmanuals", shop_results, max_docs=2)
        _show_text_chunks("servicetools", tools_results, max_docs=2)
        st.write("プロンプト（ユーザー）")
        st.code(user_prompt)


if __name__ == "__main__":
    main()
