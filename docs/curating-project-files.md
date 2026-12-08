# What project files the agent can see

## The rule
The agent is only available to Nalaquq's GIS technicians. It is not public. **Anything in the `context`
folder can come up in its answers**, so `context` holds what helps the technicians do GIS work. Contracts,
money and email threads don't help with that, and they would crowd out useful answers.

## What we decided (2026-12-08)
From the NSF CIVIC project folder, keep **only the scientific and technical details**:

| Kept | Why |
|---|---|
| Phase 2 field and training notes (GPS survey readme, training activity notes, week-2 training plan) | How the technicians actually work |
| The science sections of the Phase 1 and Phase 2 proposals: summary, project description, references, equipment and facilities, data management plan | What the project studies and how |

Everything else was **moved out** of `context`: emails, invoices, contracts, budgets, receipts, banking
and vendor paperwork, compliance forms, CVs and reviewers' comments. Nothing was deleted. The files sit in a
separate archive folder outside the project, and a log lists every file moved and why.

## How the proposals were trimmed
A full NSF proposal (about 120 pages) mixes science with budgets, salaries and CVs. Instead of keeping or
dropping the whole file, a tool copied only the science pages into a new, shorter PDF:
- Phase 1: 18 of 122 pages
- Phase 2: 26 of 120 pages

The full proposals went to the archive with everything else.

## If you add new project files later
Put science and technical material, such as field notes, reports and data descriptions, in `context`. Keep
money, contracts and personal details out. If you aren't sure, leave it out and ask.

The tool that did this (`tools/curate_context.py`) follows a short list in `tools/nsf_curation.json`. Run
again, it moves any new non-approved file in the NSF folder to the archive. It always shows its plan first
and changes nothing until it is run with `--apply`.
