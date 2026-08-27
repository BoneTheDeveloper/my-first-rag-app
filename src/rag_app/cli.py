"""Chat with your PDF in a continuous loop — the app's CLI entry point."""

import asyncio

from rag_app.infra.database import AsyncSessionLocal
from rag_app.retrieval.retriever import answer_question


async def run_chat():
    print("\n--- PDF Chatbot Initialized ---")
    print("Type 'exit' or 'quit' to stop.")

    async with AsyncSessionLocal() as session:
        while True:
            # 1. Wait for the user to type a question
            user_question = input("\nYour Question: ")

            # 2. Allow the user to break the loop and close the program
            if user_question.lower() in ["exit", "quit"]:
                print("Shutting down chatbot. Goodbye!")
                break

            # 3. Send the question through our RAG chain
            result = await answer_question(user_question, session)

            # 4. Clean up and print the final answer
            print(f"Answer: {result['answer']}")


def main() -> None:
    asyncio.run(run_chat())


if __name__ == "__main__":
    main()
