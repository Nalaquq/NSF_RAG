# Using the prototype

## Start it
In a terminal, in the project folder:
```
tools/start.sh
```
Wait until it says Open WebUI is starting (the first time takes a few minutes), then open
**http://localhost:3100** in a browser. The first time, create an account. The first account becomes the
administrator, and it's stored only on this computer. Pick **nsf-gis-agent** and ask a question.

To stop it, press `Ctrl-C` in the terminal.

## What you'll see
- The answer, with numbers like [1] or [2] pointing to the passages it used.
- Sometimes a line like *Searching the knowledge base for "base station height"…*. That's the agent deciding
  it needs more information and searching again by itself. This is what makes it an agent.
- A **Sources** list at the bottom with the file and page of every passage it was given. A program writes
  this list, not the AI, so it is always accurate.

## Change how it answers
The agent's instructions are two plain text files:
- `src/prompts/system_prompt.md`: who it is, who it's talking to, how to cite, reading level, ArcGIS focus.
- `src/prompts/tool_instructions.md`: when it should search again.

Edit, save, and ask again. No restart is needed. Tips:
- Start a **new chat** for each test, so earlier answers don't influence it.
- Keep a short list of test questions and ask them after each change, so you can compare.
- Change one thing at a time.

## Test questions that worked well (2026-12-08)
- "How do I set up the Emlid base station over a known point?" (from the training notes)
- "Is the Kanektok River about to avulse into Uyak Creek?" (from Luke Stork's thesis: not imminent)
- "Which State Plane zone should we use in Quinhagak?" (Alaska Zone 7; from `knowledge.md`)
- "What is a choropleth map?" / "What is a buffer in GIS?" (from the textbooks)
- "What is a good recipe for chocolate cake?" (it should politely say that's outside its knowledge)

## Be careful with
The AI model is small, so it runs on this laptop, and it sometimes **makes up specific details**: zone
numbers, EPSG codes, exact ArcGIS menu names. Check those against the cited source. If it gets a local fact
wrong, add the right fact to `context/knowledge.md` (see "Adding new data" in the readme). It will use it
from then on.

## Internet search
Once a search key has been added (see "Internet search" in the readme), the agent can look things up online.
You'll see lines like *Searching the web for "ArcGIS Pro georeference"…* and *Reading https://pro.arcgis.com/…*,
and web pages are listed under **Web sources** at the bottom of the answer.

- The free search plan allows 1,000 searches a month, and the agent stops itself at 900. Repeated searches are free.
- The search words go to the search company, so don't type names or private project details into questions
  you expect it to search for. Your documents never leave the computer.
- Pages it read are **not** added to its knowledge automatically. To keep a good one, run
  `python3 tools/review_web_pages.py` and approve it.

## Adding data
See **"Adding new data to the vector database"** in the main `readme.md`. For GIS datasets, fill in a
data card from `docs/templates/gis-data-card.md`.
