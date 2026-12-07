from langchain_core.messages import HumanMessage, AIMessage

from agent_core import run

chat_history = []

print("Research assistant ready. Type 'exit' to quit.\n")

while True:
    query = input("You: ").strip()
    if query.lower() in ("exit", "quit", "salir"):
        print("Bye!")
        break
    if not query:
        continue

    answer = run(query, chat_history)

    print("\n" + "=" * 50)
    print(answer)
    print("=" * 50 + "\n")

    chat_history.append(HumanMessage(content=query))
    chat_history.append(AIMessage(content=answer))
