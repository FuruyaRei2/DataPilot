"""Download pinned ONNX files, verify before installing, never load remote Python."""

import hashlib
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1] / ".rag/models"
MODELS = {
    "bge": (
        "bge-small-zh-v1.5", "75c43b069aac4d136ba6bc1122f995fedcfd2781",
        "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc",
        "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
    ),
    "rerank": (
        "bge-reranker-base", "280bcc27a84e0b898c251e06fddb25171bd9b101",
        "dd98f3e67837d23210a6b7550c08cced4f61845b940ac45be3565840a10f3244",
        "48564c5c7d3fa64d85d95e65414a542385f88b0f128fd8d4163fd7a57f2be05c",
    ),
}


def matches(path, expected):
    if not path.is_file():
        return False
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() == expected


def download():
    for folder, (name, rev, model, tokenizer) in MODELS.items():
        base = f"https://huggingface.co/Xenova/{name}/resolve/{rev}/"
        directory = ROOT / folder
        directory.mkdir(parents=True, exist_ok=True)
        for remote, local, digest in [
            ("onnx/model_quantized.onnx", "model.onnx", model),
            ("tokenizer.json", "tokenizer.json", tokenizer),
        ]:
            path = directory / local
            if not matches(path, digest):
                with NamedTemporaryFile(dir=directory, delete_on_close=False) as tmp:
                    tmp.close()
                    subprocess.run(["curl", "-fsSL", "--retry", "2", "-o", tmp.name, base + remote],
                                   check=True)
                    if not matches(Path(tmp.name), digest):
                        raise ValueError(f"文件校验失败：{name}/{remote}")
                    Path(tmp.name).replace(path)
            print(f"OK {folder}/{local}")


if __name__ == "__main__":
    download()
