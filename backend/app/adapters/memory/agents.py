from langchain_core.embeddings import DeterministicFakeEmbedding, Embeddings


class FakeEmbeddingProvider:
    model = "fake-embedding"

    def __init__(self, dimensions: int = 8) -> None:
        self.dimensions = dimensions

    def embeddings(self) -> Embeddings:
        return DeterministicFakeEmbedding(size=self.dimensions)
