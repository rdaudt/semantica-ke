# Plan for the site-wide WorkSafeBC knowledge base and demo

Develop and approve the new ontology first, build the site-wide knowledge base with it, then evolve the demo to explore both the larger graph and the ontology.

## 1. Develop a new ontology from across the site

- Build a site inventory from robots-permitted sitemaps and links. Select representative pages across site sections and content types for ontology discovery. Reserve separate pages from each major content type for validation.
- Use the discovery pass to propose classes and relationships with exact source excerpts. Review proposals to consolidate synonyms, define relationship endpoints, and document which statements each source can support. Preserve the distinction between regulation, quoted regulation, and guidance. Add categories for other content based on the inventory.
- Run constrained extraction on the held-out pages. Review coverage gaps, incorrect relationships, and authority errors. Approve and version the OWL vocabulary, source classification rules, and expected extraction examples before the full build.

## 2. Ingest the site and build the knowledge base

- Crawl all eligible public English HTML on worksafebc.com. Record every discovered URL as ingested, excluded, or failed. Exclude PDFs, ASHX downloads, and other languages. Preserve headings, canonical URLs, available section identifiers, and exact source excerpts.
- Generalize the pilot's regulation and guideline extraction and publication pipeline. Load the approved ontology as a build input for candidate extraction and relationship validation. Index every eligible text chunk, including chunks that produce no graph facts.
- Use risk-based review. Require individual human approval for regulatory obligations, authority-sensitive claims, and uncertain cases. Allow routine facts through after automated checks and a human sample audit. Record decisions, preserve qualifiers and exceptions, and keep ambiguous entities separate.
- Make extraction and embedding resumable by batch. Validate the graph, indexes, provenance, and ontology version before promoting the snapshot. Retain the prior snapshot for rollback. Preserve Context API endpoints and response fields, and document the expanded source categories for clients that currently assume two values.

## 3. Evolve the demo for thousands of graph nodes

- Keep **Ask WorkSafeBC** on the left. Retain the full overview for the pilot. For large snapshots, start with graph counts and server-side search by entity label, class, predicate, or section. Selecting a result opens its one-hop neighborhood. Limit each neighborhood to **100 nodes and 200 edges**, keep the selection visible, and indicate when the view is limited.
- For Graph and Hybrid results, highlight the paths attached to returned evidence. Keep each resolved path intact and link it to its excerpt. Show textual steps for paths that cannot be resolved uniquely. Check snapshot IDs before applying overlays.
- Verify that opening the demo avoids downloading the full large graph. Test search outside the visible neighborhood, high-degree nodes, and evidence path loading with a synthetic graph of several thousand nodes and with the published site-wide snapshot.

## 4. Add visual ontology exploration

- Add a **Knowledge graph | Ontology** switch above the right-hand panel. Read the published OWL file and show its version, searchable definitions, and counts of where each term appears in the graph.
- Show a labeled overview for small vocabularies. For an expanded ontology, let users select a class to explore its immediate relationships and search the full vocabulary. Include declared classes and relationships that have no facts in the current snapshot.
- Add **Show in ontology** to graph relationships. Show the declared endpoint classes alongside the actual endpoint types of the selected fact. Restore the graph viewport and evidence selection on return.

Before the final rehearsal, verify that a regulation, a guideline, and a page from another site section each produce correctly attributed evidence. Walk through one Graph or Hybrid answer from citation to excerpt, from excerpt to graph path, and from a graph relationship to its ontology definition.
