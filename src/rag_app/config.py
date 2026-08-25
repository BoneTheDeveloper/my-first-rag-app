"""Environment loading and tunable constants for the RAG pipeline."""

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

# Retriever
RETRIEVER_K = 2

# LLM
LLM_MODEL = "gemini-3.5-flash"
LLM_TEMPERATURE = 0
