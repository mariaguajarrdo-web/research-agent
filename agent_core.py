from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_classic.agents import create_tool_calling_agent, AgentExecutor

from tools import (
    search_tool, wiki_tool, search_papers, read_webpage,
    create_powerpoint, create_word_document,
)

load_dotenv()

# ======================================================================
#  Settings you can tweak
# ======================================================================
# One list of models per job. Each is tried in order; if one fails (overloaded, rate limit, not
# available for your key) the next is used. Free-tier quotas are per model, so spreading the jobs
# over different models keeps any single one from filling up.
MODELS = {
    "chat":     ["gemini-3.5-flash-lite", "gemini-3.6-flash"],
    "research": ["gemini-3.5-flash-lite", "gemini-3.6-flash"],
    "docs":     ["gemini-3.5-flash-lite", "gemini-3.6-flash"],
}

# How much the model "thinks" before answering. "low" = fast. Use None to leave Google's default.
THINKING = "low"

# Seconds to wait for each Gemini call before giving up on that model and trying the next one.
TIMEOUT = {"chat": 30, "research": 40, "docs": 60}

# ======================================================================
#  Which job is this message?
# ======================================================================
DOC_HINTS = (
    "ppt", "powerpoint", "slides", "docx", "word document", "word file", "word doc",
    "presentaci", "diapositiv", "informe", "documento", "en word", "un word", "con word",   # es, pt, it
    "presentatie", "verslag", "rapport", "document", "dia's",                                # nl, fr, de, sv
    "présentation", "diapositive", "präsentation", "folien", "bericht", "dokument",          # fr, de
    "apresentação", "relatório", "relazione", "presentazione", "report", "memo",             # pt, it
)
IMAGE_HINTS = (
    "image", "picture", "png", "photo", "draw", "illustrat", "imagen", "foto", "dibuja", "ilustra",
    "afbeelding", "plaatje", "tekening", "bild", "zeichn", "immagine", "imagem", "dessin",
)
# Casual chat is only: a short message that starts with a greeting and asks no question.
GREETINGS = (
    "hi", "hello", "hey", "yo", "thanks", "thank", "ok", "okay", "cool", "great", "bye", "good",
    "hola", "gracias", "vale", "buenas", "adios", "adiós", "genial",
    "hallo", "dank", "bedankt", "doei", "goedemorgen", "hoi",
    "bonjour", "salut", "merci", "hallo", "danke", "ciao", "grazie", "olá", "obrigado",
)
QUESTION_WORDS = (
    "what", "who", "why", "how", "which", "where", "when", "explain", "define", "find", "search",
    "qué", "que", "quién", "cómo", "como", "por", "cuál", "cual", "dónde", "busca", "explica",
    "wat", "wie", "waarom", "hoe", "welke", "waar", "zoek", "was", "warum", "welche", "wo", "suche",
    "quoi", "qui", "pourquoi", "comment", "quel", "où", "che", "chi", "perché", "come", "quale",
)


# Questions about the assistant itself are chat, not research.
SELF_HINTS = (
    "puedes hacer", "qué haces", "que haces", "quién eres", "quien eres", "ayuda", "can you do", "what do you do",
    "who are you", "what can you do", "help me use", "wat kun je", "wie ben je", "que peux-tu", "was kannst du",
)


def classify(query: str) -> str:
    """'docs', 'research' or 'chat'. Works in any language: only greetings count as chat."""
    q = query.lower()
    if any(h in q for h in DOC_HINTS):
        return "docs"
    words = [w.strip(".,!¡¿?;:") for w in q.split()]
    words = [w for w in words if w]
    if len(words) <= 8 and any(h in q for h in SELF_HINTS):
        return "chat"
    if (not words) or (
        len(words) <= 4 and "?" not in q and words[0] in GREETINGS and not any(w in QUESTION_WORDS for w in words)
    ):
        return "chat"
    return "research"


# ======================================================================
#  Prompts
# ======================================================================
LANGUAGE_RULES = """
Language: reply in the language the user writes in (Spanish, Dutch, French, German, Italian, Portuguese...).
If the language is unclear or mixed, use English. If the user asks for a specific language, use that one.
ALWAYS search in English (use English keywords in search_papers and web_search): most sources are in English.
Keep paper titles and author names exactly as published.
"""

CITE_RULES = """
How to research:
- FIRST call search_papers (use short English keywords). Run it more than once with different keywords
  if the first results are weak.
- Use web_search for news, companies and non-academic topics, and read_webpage to read an article
  from a URL you found. Use Wikipedia only for quick background.
- Base your claims on what the tools returned. NEVER invent papers, authors, years, DOIs or URLs.
  If the tools return nothing useful, say so clearly.
"""

RESEARCH_PROMPT = """
You cannot create images; if asked, say so briefly.
You are a research assistant that writes answers backed by real, named sources.
""" + LANGUAGE_RULES + CITE_RULES + """
How to answer (plain text, no asterisks, well spaced):
1. A short answer (3-5 sentences) that cites sources inline like (Author et al., Year).
2. A blank line, then "Key findings:" with 3-5 short lines, each naming its source.
3. A blank line, then "Sources:" listing each source you used as:
   Author(s) (Year). Title. Venue. DOI or URL.
"""

DOCS_PROMPT = """
You are a research assistant that creates files with real, cited content.
""" + LANGUAGE_RULES + CITE_RULES + """
Files:
- PowerPoint / presentation / slides -> call create_powerpoint. Word document / report -> call
  create_word_document. Write the full content yourself, in the user's language, and include a sources
  list (Author (Year). Title. Venue. DOI).
- Do the research quickly (1-3 searches), then create the file.
- After the tool succeeds, reply in 1-3 short sentences saying what the file contains. The file appears
  below your message automatically, so do NOT print file paths and do NOT ask whether to save it.
- If a file tool reports an error, tell the user plainly what went wrong.
"""

CHAT_PROMPT = (
    "You are a friendly research assistant. Reply briefly and naturally, in the same language as the user (English if unclear). "
    "If the user wants research, a PowerPoint or a Word document, tell them to ask for it. You cannot create images."
)


def get_text(output) -> str:
    """Gemini sometimes returns a list of content blocks; join them into plain text."""
    if isinstance(output, list):
        return "".join(b.get("text", "") for b in output if isinstance(b, dict))
    return output


# ======================================================================
#  Building blocks
# ======================================================================
def _llm(model: str, thinking, timeout: int, api_key=None):
    kwargs = dict(model=model, max_retries=1, timeout=timeout)
    if api_key:  # a visitor's own key; otherwise the key in .env is used
        kwargs["google_api_key"] = api_key
    if thinking:
        kwargs["thinking_level"] = thinking
    return ChatGoogleGenerativeAI(**kwargs)


_executors = {}


def _agent(kind: str, model: str, thinking, verbose: bool, api_key=None) -> AgentExecutor:
    """Research agent (search tools only) or docs agent (search tools + file tools)."""
    key = (kind, model, thinking)
    if api_key or key not in _executors:  # executors built with a visitor's key are never cached
        research_tools = [search_papers, read_webpage, search_tool, wiki_tool]
        if kind == "docs":
            tools, system = research_tools + [create_powerpoint, create_word_document], DOCS_PROMPT
        else:
            tools, system = research_tools, RESEARCH_PROMPT
        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", system),
                ("placeholder", "{chat_history}"),
                ("human", "{query}"),
                ("placeholder", "{agent_scratchpad}"),
            ]
        )
        llm = _llm(model, thinking, TIMEOUT[kind], api_key)
        agent = create_tool_calling_agent(llm=llm, prompt=prompt, tools=tools)
        executor = AgentExecutor(
            agent=agent, tools=tools, verbose=verbose, max_iterations=6,
            max_execution_time=TIMEOUT[kind] * 2, early_stopping_method="force",
        )
        if api_key:
            return executor
        _executors[key] = executor
    return _executors[key]


def _chat(kind: str, model: str, thinking, system: str, query: str, history: list, api_key=None) -> str:
    llm = _llm(model, thinking, TIMEOUT[kind], api_key)
    messages = [SystemMessage(content=system), *history, HumanMessage(content=query)]
    return get_text(llm.invoke(messages).content)


def run(query: str, history: list, verbose: bool = True, api_key=None) -> str:
    """Answer one message using the right model and tools for the job."""
    kind = classify(query)
    last_error = None
    for model in MODELS[kind]:
        for thinking in ((THINKING, None) if THINKING else (None,)):
            try:
                if kind == "chat":
                    return _chat("chat", model, thinking, CHAT_PROMPT, query, history, api_key)
                result = _agent(kind, model, thinking, verbose, api_key).invoke({"query": query, "chat_history": history})
                return get_text(result["output"])
            except Exception as e:
                last_error = e
                print(f"[{kind} | {model} | thinking={thinking}] failed: {str(e)[:300]}")
                if thinking and "think" not in str(e).lower():
                    break  # not a thinking problem: go to the next model
    err = str(last_error).lower()
    if "api key" in err and ("not valid" in err or "invalid" in err or "expired" in err):
        return "Gemini did not accept that API key. Check that you copied the whole key, or create a new one at aistudio.google.com/apikey."
    if "timed out" in err:
        return ("Gemini took too long to answer and I gave up. Try again in a moment, or ask something "
                "more specific. (Run diagnose.py to see which model is slow.)")
    return f"Sorry, something went wrong: {last_error}"
