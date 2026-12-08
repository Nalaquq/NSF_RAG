# Open GIS textbooks

## Why
Our own documents explain *our* project. Free textbooks fill in the basics, such as what a datum is,
how map projections work, and what satellites can and can't see, so the agent can explain these
to a new technician.

## What we decided (2026-12-08)
Use **all** the open textbooks we found, including those marked "non-commercial" (NC).
NC books are fine for free training. The agent is internal to Nalaquq's GIS technicians. If it is ever used for paid work, check the NC books first.

## What we have
11 of the 19 books are already in `context/gis_textbooks/`. The full list, with licenses, is in that
folder's `catalog.md`. It is updated automatically.

| Topic | Books we have |
|---|---|
| GIS basics | GIS Commons; Essentials of GIS; The Nature of Geographic Information |
| GPS, surveying, datums | Surveying and Mapping (TU Delft); Geodesy for the Layman; NOAA State Plane manual |
| Map projections | USGS *Map Projections: A Working Manual* |
| Remote sensing | Remote Sensing (Knudby) |
| Software practice | QGIS Training Manual |
| Map design | Mapping for a Sustainable World; Web Mapping workbook |

## Seven books need a person to download them
Some websites refuse downloads from programs and only let a person in a web browser download
(Pressbooks, Springer and PDXScholar). Two books exist only as web pages with no download.
We don't try to get around those blocks.

**How to add one:**
1. Open `context/gis_textbooks/catalog.md` and find **"To add by hand"**.
2. Click the link, then use the site's *Download* button (usually "Download this book → PDF").
3. Save the file in `context/gis_textbooks/manual/` with **exactly** the file name shown.
4. Run `python3 tools/fetch_textbooks.py --status`. The book's status changes to "present".

One Penn State course (GPS and GNSS) has been taken offline. The TU Delft and NOAA books cover the same topics.

## Getting the books again, or adding new ones
```
python3 tools/fetch_textbooks.py
```
This downloads any book that's missing and skips the ones already there. To add a new book, a developer
adds one entry to `tools/textbooks.json` with its title, license and link.

## What the licenses mean (plain language)
| License | Meaning for us |
|---|---|
| Public domain | No restrictions (US government publications) |
| CC BY | Use freely; credit the authors. The agent's source list does this |
| CC BY-SA | Same as CC BY; if we publish a changed version, it must keep the same license |
| CC BY-NC / BY-NC-SA | As above, but not for paid or commercial work |

## Gaps
We found no free textbook on drone mapping (photogrammetry) or on rivers changing course (avulsion).
Luke Stork's thesis and our own training modules are the best sources for those.
