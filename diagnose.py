"""Measures how long each Gemini model takes. Run it with:  python diagnose.py

It tries every model in agent_core.MODELS, first with a plain question and then with the research
tools attached, and prints the seconds each one took (or the error)."""
import time

from agent_core import MODELS, THINKING, _llm
from tools import search_papers, read_webpage, search_tool, wiki_tool

models = []
for lst in MODELS.values():
    for m in lst:
        if m not in models:
            models.append(m)


def timed(label, fn):
    start = time.time()
    try:
        fn()
        print(f"   {label:<22} {time.time() - start:5.1f} s   OK")
    except Exception as e:
        print(f"   {label:<22} {time.time() - start:5.1f} s   FAILED: {str(e)[:120]}")


for model in models:
    print(model)
    llm = _llm(model, THINKING, timeout=90)
    timed("plain question", lambda: llm.invoke("Say hello in one short sentence."))
    bound = llm.bind_tools([search_papers, read_webpage, search_tool, wiki_tool])
    timed("with 4 research tools", lambda: bound.invoke("Find papers about LLM agents that use tools."))
    print()
