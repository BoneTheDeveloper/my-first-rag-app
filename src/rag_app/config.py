"""Environment loading and tunable constants for the RAG pipeline."""

import os

from dotenv import load_dotenv

# Load environment variables (e.g. GOOGLE_API_KEY) from the .env file
load_dotenv()

# Source document
PDF_PATH = "TechCorp_Official_Employee_Handbook.pdf"

# Chunking
CHUNK_SIZE = 500
CHUNK_OVERLAP = 50

# Vector store
PERSIST_DIRECTORY = "./chroma_db"
EMBEDDING_MODEL = "gemini-embedding-001"

# Output width of EMBEDDING_MODEL. Measured against the live API, not assumed:
# len(build_embeddings().embed_query("dimension probe")) == 3072.
# Re-measure and add a migration if EMBEDDING_MODEL ever changes.
EMBEDDING_DIM = 3072

# Database. The +asyncpg driver prefix is required by both SQLAlchemy's async
# engine and Chainlit's SQLAlchemy data layer.
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/mydb"
)

# Retriever
RETRIEVER_K = 2

# LLM
LLM_MODEL = "gemini-3.5-flash"
LLM_TEMPERATURE = 0
