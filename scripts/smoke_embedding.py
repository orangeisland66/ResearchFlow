"""下载并验证真实 BGE-M3。首次运行需约数 GB 模型空间，不衡量检索质量。"""

import math
import os


def main():
    os.environ["EMBEDDING_PROVIDER"] = "bge"
    from app.core.config import get_settings
    from app.services.embedding_service import get_embedding

    get_settings.cache_clear()
    provider = get_embedding()
    vectors = provider.encode(
        ["医学影像三维重建", "Three-dimensional reconstruction of medical images"]
    )
    assert len(vectors) == 2
    assert all(len(vector) == 1024 for vector in vectors)
    assert all(all(math.isfinite(value) for value in vector) for vector in vectors)
    norms = [math.sqrt(sum(value * value for value in vector)) for vector in vectors]
    assert all(abs(norm - 1) < 1e-3 for norm in norms)
    print({"model": provider.identity, "dimension": 1024, "normalized": True})


if __name__ == "__main__":
    main()
