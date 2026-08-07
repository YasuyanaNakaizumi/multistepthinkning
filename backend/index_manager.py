"""
Azure AI Searchインデックス管理スクリプト
インデックスの作成、削除、データ管理を行う
"""
import argparse
from services import SearchService, BlobService

def create_index():
    """インデックスを作成"""
    search_service = SearchService()
    result = search_service.create_index()
    print(f"インデックスを作成しました: {result.name}")

def delete_index():
    """インデックスを削除"""
    search_service = SearchService()
    if search_service.delete_index():
        print("インデックスを削除しました")
    else:
        print("インデックスの削除に失敗しました")

def delete_document(document_name: str):
    """特定のドキュメントを削除（AI SearchとBlob両方）"""
    search_service = SearchService()
    blob_service = BlobService()
    
    # AI Searchから削除
    search_count = search_service.delete_by_document_name(document_name)
    print(f"AI Searchから{search_count}件のレコードを削除しました")
    
    # Blobから削除
    blob_count = blob_service.delete_document_folder(document_name)
    print(f"Blobから{blob_count}件のファイルを削除しました")

def delete_bookmark(document_name: str, bookmark_title: str):
    """特定の栞を削除（AI SearchとBlob両方）"""
    search_service = SearchService()
    blob_service = BlobService()
    
    # AI Searchから削除
    search_count = search_service.delete_by_bookmark(document_name, bookmark_title)
    print(f"AI Searchから{search_count}件のレコードを削除しました")
    
    # Blobから削除
    blob_count = blob_service.delete_bookmark_folder(document_name, bookmark_title)
    print(f"Blobから{blob_count}件のファイルを削除しました")

def delete_all():
    """全データを削除"""
    search_service = SearchService()
    
    count = search_service.delete_all()
    print(f"AI Searchから{count}件のレコードを削除しました")
    print("注意: Blobのデータは手動で削除してください")

def list_documents():
    """登録されているドキュメント一覧を表示"""
    search_service = SearchService()
    blob_service = BlobService()
    
    print("\n=== AI Search登録済みドキュメント ===")
    docs = search_service.list_all_documents()
    
    # ドキュメント名でグループ化
    doc_groups = {}
    for doc in docs:
        doc_name = doc.get("document_name", "Unknown")
        if doc_name not in doc_groups:
            doc_groups[doc_name] = []
        doc_groups[doc_name].append(doc)
    
    for doc_name, bookmarks in doc_groups.items():
        print(f"\n📄 {doc_name}")
        for bm in bookmarks:
            print(f"   📑 {bm.get('bookmark_title', 'Unknown')} (p.{bm.get('page_start', '?')}-{bm.get('page_end', '?')})")
    
    print(f"\n合計: {len(doc_groups)}ドキュメント, {len(docs)}栞")
    
    print("\n=== Blob Storage登録済みドキュメント ===")
    blob_docs = blob_service.list_documents()
    for doc in blob_docs:
        print(f"  📁 {doc}")

def main():
    parser = argparse.ArgumentParser(description="Azure AI Searchインデックス管理")
    subparsers = parser.add_subparsers(dest="command", help="コマンド")
    
    # create-index
    subparsers.add_parser("create-index", help="インデックスを作成")
    
    # delete-index
    subparsers.add_parser("delete-index", help="インデックスを削除")
    
    # delete-document
    delete_doc_parser = subparsers.add_parser("delete-document", help="ドキュメントを削除")
    delete_doc_parser.add_argument("document_name", help="ドキュメント名")
    
    # delete-bookmark
    delete_bm_parser = subparsers.add_parser("delete-bookmark", help="栞を削除")
    delete_bm_parser.add_argument("document_name", help="ドキュメント名")
    delete_bm_parser.add_argument("bookmark_title", help="栞タイトル")
    
    # delete-all
    subparsers.add_parser("delete-all", help="全データを削除")
    
    # list
    subparsers.add_parser("list", help="登録済みドキュメント一覧")
    
    args = parser.parse_args()
    
    if args.command == "create-index":
        create_index()
    elif args.command == "delete-index":
        confirm = input("本当にインデックスを削除しますか？ (yes/no): ")
        if confirm.lower() == "yes":
            delete_index()
    elif args.command == "delete-document":
        confirm = input(f"ドキュメント '{args.document_name}' を削除しますか？ (yes/no): ")
        if confirm.lower() == "yes":
            delete_document(args.document_name)
    elif args.command == "delete-bookmark":
        confirm = input(f"栞 '{args.bookmark_title}' を削除しますか？ (yes/no): ")
        if confirm.lower() == "yes":
            delete_bookmark(args.document_name, args.bookmark_title)
    elif args.command == "delete-all":
        confirm = input("本当に全データを削除しますか？ (yes/no): ")
        if confirm.lower() == "yes":
            delete_all()
    elif args.command == "list":
        list_documents()
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
