# What we are building

## The short version
A private assistant (an **agent**) that Nalaquq's GIS technicians can ask questions such as
"How do I set up the Emlid base station on a known point?" or "What does Luke's thesis say about Uyak
Creek?". It answers using **our own documents**, such as the training modules, the project files, Luke Stork's
thesis and free GIS textbooks, and it says which document each answer came from.

## Why not just use ChatGPT?
- **It runs on our own computer.** Nothing is sent to an outside company.
- **Only Nalaquq's GIS technicians can use it.** It is not on the public internet.
- **It answers from our documents.** A general chatbot doesn't know the Qanirtuuq, our datums or
  our training plan.
- **It shows its sources**, so a technician can check the answer.

## Why an "agent" and not a "chatbot"?
A chatbot only talks. An **agent** can also **do things**: it decides when it needs more information and
uses **tools** to get it. Ours will be able to look up our documents and check our drone and mapping
services (Skydio Cloud, ArcGIS Online, ESRI Site Scan) for up-to-date information.

## How it works
The full picture is the stack diagram in [`img/NSF_RAG.svg`](../img/NSF_RAG.svg). Step by step:

1. **Build the library (then keep it current).** Our documents, files that users upload, and results
   from our drone and mapping services are cut into short passages. Each passage is turned into a list of
   numbers that captures its *meaning*, and everything is saved in a **Parquet vector database** (a compact
   table). A **scheduled checker** visits the drone and mapping services regularly and adds what's new.
2. **Ask.** A technician types a question in **Open WebUI**, a chat page like ChatGPT. Open WebUI keeps
   each person's chat history in its own user database.
3. **Look things up.** The agent finds the passages whose meaning is closest to the question. It puts them
   into its instructions (the **system prompt**), together with a list of the tools it may use.
4. **Think and use tools.** The language model runs in **Ollama** on our own computer. If it needs more
   than the passages, it calls a tool, for example the checker for Skydio, ArcGIS Online or Site Scan,
   and reads the result.
5. **Answer.** It writes an answer and lists the documents it used, so the technician can check them.

This "look things up first" approach is called **RAG** (retrieval-augmented generation). It works like an
open-book exam: the model answers from the pages in front of it, not from memory.

```
 Technician ──▶ Open WebUI ──▶ the agent ──▶ Ollama (the AI model)
                    │              │   ▲
                    ▼              │   └── tools: API checker ──▶ Skydio · ArcGIS Online · Site Scan
             user history          ▼
                         Parquet vector database ◀── our documents · uploads · scheduled API results
```

## Where things live
| Folder | What's in it |
|---|---|
| `context/` | The documents the agent learns from, plus `knowledge.md`, our running notes |
| `tools/` | Helper programs we run by hand (for example the document crawler) |
| `src/` | The agent application itself (not built yet) |
| `tests/` | Automatic checks that make sure changes don't break anything |
| `docs/` | These plain-language guides |
| `data/` | Files the programs generate (the document list, later the Parquet vector database) |
| `img/` | The stack diagram |

## Status (2026-12-08)
- Done: document crawler; 11 open textbooks downloaded (7 more need a manual download); NSF folder
  trimmed to science and technical material only.
- Next: build the Parquet vector database from `context/`, then the agent and its tools.
