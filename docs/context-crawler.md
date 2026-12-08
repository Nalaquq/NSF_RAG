# Keeping track of our documents (the context crawler)

## What it is for
The `context` folder holds everything the agent will learn from. Files get added over time
(new reports, new textbooks, new training notes). At the start of each work session, the **crawler**
makes a fresh list of everything in the folder, so we always know what's there and what changed.

## What it does
1. Looks at every file in `context/`, including files in subfolders.
2. Notes each file's name, type (PDF, Word, Excel, email…), size and date.
3. Gives each file a **fingerprint** (a long code computed from its contents). If a file's contents
   change, so does its fingerprint, which is how the crawler spots edits. Two files with the same
   fingerprint are identical copies.
4. Collects web links written inside text and markdown files (not inside the textbooks, whose links
   are just references from the books).
5. Compares the new list with the last one and reports what is **new**, **changed** or **removed**.
6. Saves:
   - a spreadsheet-style list, `data/context_inventory.csv` (opens in Excel);
   - a summary at the bottom of `context/knowledge.md`, between two marker lines.

It **never changes, moves or deletes** your documents, and it never changes the notes you wrote by
hand in `knowledge.md`. Only the part between the markers is replaced.

## How to run it
From the project folder, in a terminal:

```
python3 tools/crawl_context.py
```

To preview the summary without saving anything:

```
python3 tools/crawl_context.py --dry-run
```

## What it skips
- Hidden files (names starting with a dot).
- Temporary Office "lock" files (names starting with `~$`).
- `…:Zone.Identifier` files that Windows adds to downloads.
- Shortcuts (links) that point outside the folder.

## What it found
- First run (before clean-up): 223 files, mostly NSF CIVIC emails and PDFs. It also caught two PDFs
  without a proper file extension and one budget spreadsheet saved twice.
- After the clean-up and the textbook downloads: 41 files, about 400 MB (5 NSF science files,
  Luke Stork's thesis, and the textbooks).
