from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rag_app.infra.models import Document


class DocumentRetriever:
    """Encapsulates vector search logic against PostgreSQL/pgvector."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def search(
        self, query_vector: list[float], top_k: int = 2
    ) -> list[Document]:
        """Retrieve the top_k most similar documents using cosine distance."""
        stmt = (
            select(Document)
            .order_by(Document.embedding.cosine_distance(query_vector))
            .limit(top_k)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
