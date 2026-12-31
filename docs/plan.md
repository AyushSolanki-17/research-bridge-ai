# Plan

Work from top to bottom. Each item must work from start to finish before the next begins.

## Done

- [x] Search by title, topic, DOI or OpenAlex ID. See [search](features/search.md).
- [x] Paper details. See [paper details](features/paper-details.md).
- [x] Papers it cites and papers that cite it. See [references and citations](features/references-and-citations.md).
- [x] Citation map for one to three steps. See [citation map](features/citation-map.md).
- [x] Source, record ID and fetch time on every paper and link. See [search](features/search.md), [paper details](features/paper-details.md), [references and citations](features/references-and-citations.md) and [citation map](features/citation-map.md).
- [x] Save answers. See [saved answers](features/saved-answers.md).
- [x] Projects, tickets, sprints and a home list for one person. See [the workspace](features/personal-mode.md).

## Next

### 1. Filters

Limit search results and the citation map by year, citation count, venue and open access.

Done when:
- Search passes filters to OpenAlex. The map applies them after fetching and always keeps the starting paper.
- A paper with an unknown value is handled by one documented rule.

### 2. First release

Done when:
- A tagged GitHub release has the built package and its checksum.
- Installing it in an empty environment works with and without the `server` extra.
- The README explains how to run the server together with the web app.

Passwords for a shared server, two roles and invitations are done. See [server mode](features/server-mode.md).

## Not planned here

AI models and stored PDFs. Add a new area only after its public scope is agreed and written in this file.
