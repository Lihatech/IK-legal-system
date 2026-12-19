"""Read-only, time-bounded QA embedding worker; stdout contains only vector IDs."""
import contextlib
import json
import sys
from pathlib import Path


def main():
    query = sys.stdin.read()
    folder = Path(__file__).resolve().parent.parent / "Legal_QA" / "legal-qa-system" / "backend"
    # Some model libraries print notices to stdout. Keep the IPC response JSON.
    with contextlib.redirect_stdout(sys.stderr):
        import faiss
        import torch
        from sentence_transformers import SentenceTransformer
        torch.set_num_threads(1)
        model = SentenceTransformer("sentence-transformers/all-mpnet-base-v2", local_files_only=True)
        index = faiss.read_index(str(folder / "legal_vectors.faiss"))
        vector = model.encode([query]).astype("float32")
        _, ids = index.search(vector, min(12, index.ntotal))
    print(json.dumps([int(i) for i in ids[0] if i >= 0]))


if __name__ == "__main__":
    main()
