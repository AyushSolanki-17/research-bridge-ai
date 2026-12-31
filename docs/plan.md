# Plan

Work from top to bottom. Each item must work from start to finish before the next begins.

## Done

- [x] Search by title, topic, DOI or OpenAlex ID. See [search](features/search.md).
- [x] Paper details. See [paper details](features/paper-details.md).
- [x] Papers it cites and papers that cite it. See [references and citations](features/references-and-citations.md).
- [x] Save answers. See [saved answers](features/saved-answers.md).
- [x] Projects, tickets, sprints and a home list for one person. See [the workspace](features/personal-mode.md).

## Next

### 1. Citation map

Follow citations for one to three steps from a starting paper.

Done when:
- A request chooses the paper, direction (cites, cited by or both), steps (1 to 3) and a maximum number of papers.
- Each step is fetched in batches, never one paper at a time.
- The answer lists papers and links. Every link says which paper cites which, and that OpenAlex reported it.
- The answer says whether it is complete, and why not if a limit or error stopped it. Papers already found are still returned.
- The same input and data give the same answer.

### 2. Filters

Limit search results and the citation map by year, citation count, venue and open access.

Done when:
- Search passes filters to OpenAlex. The map applies them after fetching and always keeps the starting paper.
- A paper with an unknown value is handled by one documented rule.

### 3. Source of each fact

Done when every paper and link carries its source, record ID and the time it was fetched, in lists as well as on the paper page.

### 4. First release

Done when:
- A tagged GitHub release has the built package and its checksum.
- Installing it in an empty environment works with and without the `server` extra.
- The README explains how to run the server together with the web app.

## Not planned here

AI models, user accounts and stored PDFs. The workspace is for one person without sign-in. Add a new area only after its public scope is agreed and written in this file.
