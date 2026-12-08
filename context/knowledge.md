1. Link to the GIS training modules created for local Yup'ik Land Managers: https://github.com/Nalaquq/qcorp-gis-training 

2. Diretories to project proposal and funding is found in NSF_CIVIC (Univ of Arkansas)

3. Luke Stork's Master's Thesis on River Avulsion: is in Stork_Thesis.pdf

4. Luke Stork's Dashboard for SWOT data is here: https://github.com/lukestork839/SWOT_Dashboard

5. We use Skydio Cloud and have the ability to integrate the API: 

6. We use ESRI AGOL ArcGIS Pro and Sitescan as well. 

7. Openwebui documentation: https://docs.openwebui.com/

8. Apache Parquet: https://parquet.apache.org/docs/  

## Synthesis: session 2026-12-08

Added by Claude Code after reading every folder. Sources are in brackets.

### The project in one paragraph
NSF CIVIC (Univ. of Arkansas, PI Carla Klehm) with Nalaquq, LLC in Quinhagak, Alaska. The goal is to model
the movement of the Qanirtuuq (Kanektok River), including avulsion risk, erosion and salmon habitat, using
remote sensing, sUAS DEMs, hydrology, digitized historical maps and Yup'ik traditional ecological knowledge
(TEK), and to train Yup'ik GIS technicians to run and update the model themselves. Phase 1 (UA2025-468,
planning) is closed. Phase 2 (UA2026-512, NSF 2527256) runs Oct 2025 to Sep 2026 plus a no-cost extension.
[NSF CIVIC/.../2024-04-30 Phase 1 proposal - science sections.pdf; .../2025-03-03 Phase 2 proposal - science sections.pdf]

### Who uses the agent, and what they do
The system is a RAG-based **agent** (not a public chatbot), available only to Nalaquq's GIS technicians.
It is not publicly accessible. [Project lead, 2026-12-08]

Architecture (stack diagram `img/NSF_RAG.svg` in the project root): Open WebUI → system prompt (retrieved
passages + tool-chain instructions) ↔ Ollama LLM, which calls tools. One tool is a scheduled API checker for
Skydio Cloud, ArcGIS Online and ESRI Site Scan. Corpus documents, user uploads and API results are appended to
the Parquet vector database; user history lives in Open WebUI's user database. [Project lead's sketch, 2026-12-08]

From the Phase 2 training notes [UA2026-512 Phase 2/7 Project Work/*.txt]:
- Differential GPS with an Emlid Reach RS3 base and rover (Emlid Flow, OPUS corrections), shooting datums
  at the Nunalleq site and ground-truthing SWOT water heights.
- Georeferencing scanned paper maps (for example a 1982 ANCSA 14(c) survey) in ArcGIS Pro, and sharing them
  in an ArcGIS Online group.
- ArcGIS Pro spatial analysis (buffers, dissolve, intersect, clip, spatial join, calculate geometry),
  projections and State Plane (Alaska zones, e.g. EPSG:26937), and cartography/layout templates.
- Skydio X10 drone mapping, 3D scans and thermography, plus search-and-rescue (SAR) support across Eek,
  Goodnews Bay and Quinhagak.
- The training notes ask for key terms (DGNSS, datums, GCPs, RTK, vertical datum, projected coordinate
  system, ground truthing) to be explained **at an 8th-grade reading level**. This should shape the
  agent's system prompt.
- Training notes say the vision is to "translate GitHub into a full LLM chatbot and website for training
  with quizzes".

### Science sources
- Stork thesis (Dec 2026, 88 pp.): SWOT pixel-cloud water-surface elevations, ArcticDEM and ADCP on the
  Kanektok and Uyak Creek. None of the three physical warning signs of avulsion is present; the gradient
  regime was stable 2023 to 2026. [Stork_Thesis.pdf]
- "Rusting rivers" (orange, possibly metal-laden floodplain streams near Quinhagak) were flagged as a
  topic during training. [GIS training plan week2.txt]

- Both proposals' data management plans and facilities sections (GPS receivers, survey software, CAST
  servers) are in the science extracts.

### Local reference facts (coordinate systems)
- Quinhagak is at about 59.75° N, 161.9° W.
- **State Plane zone for Quinhagak: Alaska Zone 7** (NAD83 code 5007; Transverse Mercator, central meridian
  162° W; each Alaska Transverse Mercator zone is 4° of longitude wide, so Zone 7 covers about 160° W to 164° W).
  In ArcGIS Pro search for "NAD 1983 StatePlane Alaska 7" or EPSG:26937 (NAD83 / Alaska zone 7, meters).
  [NOAA Manual NOS NGS 5, Appendix A (`gis_textbooks/noaa-ngs5-state-plane-1983.pdf`, p. 73); the training
  notes link https://epsg.io/26937]
- Phones and handheld GPS units record WGS84 latitude/longitude; convert to the State Plane zone (or UTM) for
  measuring distances and areas in feet or meters. [GIS training plan week2.txt]

### Open GIS textbooks
Decision 2026-12-08: use all candidates, including non-commercial licenses. 11 of 19 are in `gis_textbooks/`
(remote sensing, surveying/GNSS, QGIS, intro GIS, cartography, projections, State Plane, geodesy). 7 must be
downloaded by hand because their sites block automated downloads, and 1 (Penn State GEOG 862) is gone. Status,
licenses and instructions: `gis_textbooks/catalog.md`. Gaps: no open textbook on drone photogrammetry or
fluvial geomorphology/avulsion.

### Related local resources
- `~/qcorp-gis-training`: local clone of the GIS training modules repository (item 1 above).
- `~/code_sprint/rag`: earlier prototype of this same stack (PDFs, Parquet, FastAPI, Open WebUI, Ollama).
  qwen2.5:7b and nomic-embed-text are already pulled in Ollama on this machine, and Open WebUI 0.13.4 is
  installed at `~/.local/bin/open-webui`.

### What was taken out of context/ (decision 2026-12-08)
Only scientific and technical material from the NSF CIVIC folder stays: the three Phase 2 field/training
notes and the science sections of the Phase 1 and Phase 2 proposals. Emails, invoices, agreements, budgets,
receipts, banking and compliance forms, biosketches and panel reviews were moved out of `context/` (not
deleted; see `changelog.md`). Do not add admin material back into `context/`: everything here becomes
searchable by every Nalaquq GIS technician who uses the agent.

### Open items
- Item 5 (Skydio Cloud API) has no link or credentials location yet.
- Sitescan (item 6) has no documentation link yet.
- Worth adding (science, not yet here): the Phase 1 final report (only a SharePoint link was in email) and the
  2026 annual project report for NSF 2527256 (submitted 2026-10-09).

<!-- BEGIN AUTO-INVENTORY (generated by tools/crawl_context.py; edits here are overwritten) -->

## Context inventory (auto-generated)

Crawled 2026-12-08 16:47 EST: **41 files**, 401.7 MB. Full list: `data/context_inventory.csv`.

| Folder | Files | Size | Kinds |
|---|---:|---:|---|
| (root) | 1 | 19.4 MB | pdf 1 |
| NSF CIVIC (Univ of Arkansas) | 5 | 2.6 MB | text 3, pdf 2 |
| gis_textbooks | 35 | 379.7 MB | markdown 16, html 12, pdf 7 |

### Changes since last crawl

No changes.

### Links found in text files (21)

- <https://arcg.is/0H8S1y1> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://cdn.arcgis.com/home/item.html?id=4b2af229785e46baa31c40fadd91fcc3> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://community.esri.com/t5/arcgis-pro-questions/layout-custom-north-arrow/td-p/1149595> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://docs.emlid.com/emlid-flow/survey-with-ef/points/collector/> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://docs.emlid.com/reachrs3/> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://docs.emlid.com/reachrs3/base-setup/> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://docs.emlid.com/reachrs3/base-setup/choosing-base-setup-method/> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://docs.emlid.com/reachrs3/base-setup/determining-base-position/online-post-processing-services/opus-workflow/> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://docs.emlid.com/reachrs3/integration/arcgis-survey123/> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://docs.emlid.com/reachrs3/integration/skydio-rtk/> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://dot.alaska.gov/nreg/wintertrails/> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/2025-11-26 training activity notes.txt`)
- <https://epsg.io/26937> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://gisgeography.com/state-plane-coordinate-system-spcs/> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://github.com/kacebe/AtlantGIS> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://pro.arcgis.com/en/pro-app/latest/help/layouts/layout-files.htm#ESRI_SECTION1_C30D73392D964D51A8B606128A8A6E8F> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://support.esri.com/en-us/knowledge-base/how-to-create-a-layout-template-from-a-layout-for-diffe-000028072> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://www.colorhexa.com/> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://www.nationalgeographic.com/environment/article/alaska-orange-rivers-rusting> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://www.scientificamerican.com/article/why-are-alaskas-rivers-turning-orange/> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://www.youtube.com/watch?v=6Ju4bLvkdRc> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)
- <https://www.youtube.com/watch?v=dryU9r595t4> (in `NSF CIVIC (Univ of Arkansas)/UA2026-512 Phase 2/7 Project Work/GIS training plan week2.txt`)

<!-- END AUTO-INVENTORY -->
