"""Chat with your PDF in a continuous loop — the app's CLI entry point."""

from rag_app import config  # noqa: F401  (ensures load_dotenv() runs before any client init)
from rag_app.generation.chain import build_llm, build_rag_chain, extract_answer
from rag_app.ingestion.loaders import load_document, split_documents
from rag_app.generation.prompts import build_rag_prompt
from rag_app.retrieval.vectorstore import build_embeddings, build_vector_db, get_retriever


def main() -> None:
    document = load_document()
    chunks = split_documents(document)

    embeddings = build_embeddings()
    vector_db = build_vector_db(chunks, embeddings)
    retriever = get_retriever(vector_db)

    prompt = build_rag_prompt()
    llm = build_llm()
    rag_chain = build_rag_chain(retriever, prompt, llm)

    print("\n--- PDF Chatbot Initialized ---")
    print("Type 'exit' or 'quit' to stop.")

    while True:
        # 1. Wait for the user to type a question
        user_question = input("\nYour Question: ")

        # 2. Allow the user to break the loop and close the program
        if user_question.lower() in ["exit", "quit"]:
            print("Shutting down chatbot. Goodbye!")
            break

        # 3. Send the question through our RAG chain
        response = rag_chain.invoke(user_question)

        # 4. Clean up and print the final answer
        print(f"Answer: {extract_answer(response)}")


if __name__ == "__main__":
    main()
