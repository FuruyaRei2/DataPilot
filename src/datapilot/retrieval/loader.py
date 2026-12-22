import json
from pathlib import Path


# 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parents[3]

# 知识库目录
KNOWLEDGE_DIR = PROJECT_ROOT / "data" / "knowledge"


def load_documents(file_name: str) -> list[dict]:
    """读取 JSONL 格式的知识库文件。"""

    file_path = KNOWLEDGE_DIR / file_name

    if not file_path.exists():
        raise FileNotFoundError(f"知识库文件不存在：{file_path}")

    documents = []

    with open(file_path, "r", encoding="utf-8") as f:

        for line in f:

            line = line.strip()

            if not line:
                continue

            document = json.loads(line)

            documents.append(document)

    return documents


if __name__ == "__main__":

    documents = load_documents("business_rules.jsonl")

    print(f"成功加载 {len(documents)} 条知识")

    print("\n第一条知识：")

    print(
        json.dumps(
            documents[0],
            ensure_ascii=False,
            indent=4
        )
    )

    print("\n全部知识标题：")

    for doc in documents:
        print(f"{doc['id']} - {doc['title']}")