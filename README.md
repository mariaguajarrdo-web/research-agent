# Research Agent

An AI research assistant that answers with **real, named academic sources** (authors, year, DOI) and can create **PowerPoint** and **Word** files right inside the chat, so you decide whether to keep them.

Built with Python, LangChain, Google Gemini and Streamlit.

<!-- Add a screenshot or GIF here: ![Demo](docs/demo.gif) -->

## What it does

- **Real sources, not invented ones.** It searches the [OpenAlex](https://openalex.org) database of scholarly papers and reads web pages, and is instructed never to make up papers, authors or DOIs.
- **Creates files.** Ask for a presentation or a report and a `.pptx` / `.docx` appears in the chat with a Download button.
- **Remembers the conversation** and keeps separate **projects** in a sidebar, like ChatGPT or Claude.
- **Multilingual.** It replies in the language you write in (English by default) and always searches in English for better results.
- **Fast.** Each kind of request (chat, research, documents) gets its own model and toolset, with a fallback model and timeouts, so a slow or overloaded model does not block you.

## How it works

```
app.py         Streamlit interface (projects, chat, file downloads)
agent_core.py  Routing: classifies each message, picks the model and tools, handles fallbacks
tools.py       Tools: paper search (OpenAlex), web search, Wikipedia, web page reader,
               PowerPoint and Word creation
main.py        Optional: the same agent in the terminal
diagnose.py    Times each Gemini model so you can see which ones are slow for your key
```

Each message is classified as `chat`, `research` or `docs`. Research and docs use a LangChain tool-calling agent; plain chat skips the tools to answer quickly.

## Run it on your computer

You need Python 3.10+ and a free Gemini API key from <https://aistudio.google.com/apikey>.

```bash
git clone <this-repo-url>
cd <repo-folder>

python -m venv .venv
.venv\Scripts\activate          # Windows (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
```

Create a file named `.env` in the project folder:

```
GOOGLE_API_KEY=your_key_here
```

Then start the app:

```bash
streamlit run app.py
```

Your projects are saved locally in `projects.json` and generated files in `generated/` (both are git-ignored).

## Deploy it so anyone can try it (each visitor uses their own key)

The app has two modes, chosen automatically:

| Mode | When | API key | Chats and files |
|---|---|---|---|
| **Local** | `GOOGLE_API_KEY` is set in `.env` | Yours | Saved on your computer |
| **Public** | no key on the server | Each visitor pastes their own | Only in their browser session, never stored on the server |

To deploy on [Streamlit Community Cloud](https://streamlit.io/cloud):

1. Push this repository to GitHub (the `.gitignore` keeps your `.env` out).
2. On Streamlit Community Cloud, create a new app from the repository, with `app.py` as the main file.
3. **Do not add your own key to the app's secrets.** Leaving it out is what switches the app to public mode, so visitors are asked for their own free key and nobody spends your quota.

A visitor's key is held only in their session, is never written to disk or logs, and is gone when they close the tab. Generated files go in a private folder per visitor.

## Limitations

- Image generation was removed: Google's free tier gives no quota for image models.
- Free Gemini keys have rate limits, and some models are overloaded at times; the app falls back to another model automatically.
- Paper search covers what OpenAlex indexes. Always open a DOI before citing a source in your own work.

## Tech

Python, LangChain, Google Gemini (`langchain-google-genai`), OpenAlex API, DuckDuckGo search (`ddgs`), Streamlit, `python-pptx`, `python-docx`.
