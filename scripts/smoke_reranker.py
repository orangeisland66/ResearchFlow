"""验证真实 BGE Reranker 能输出有限数值，不据此宣称检索质量提升。"""

import math


def main():
    from app.services.retrieval_service import reranker

    scores = reranker().predict(
        [
            ("medical image reconstruction", "Reconstruction of three-dimensional medical images."),
            ("medical image reconstruction", "A recipe for baking bread."),
        ]
    )
    assert len(scores) == 2 and all(math.isfinite(float(score)) for score in scores)
    print({"reranker": "BAAI/bge-reranker-v2-m3", "pairs": 2, "finite_scores": True})


if __name__ == "__main__":
    main()
