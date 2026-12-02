# WorkSafeBC site ontology 0.2 draft

The proposed [OWL vocabulary](../semantica_ke/site_vocabulary.ttl) retains the OHS statement relationships and adds terms for services, benefits, coverage, submissions, training, and decisions. It is ready for review as a draft. The existing pilot publisher still uses its original vocabulary.

## Corpus and splits

The existing robots-aware crawler found 1,841 deferred page URLs in its one-page inventory pass. The discovery sample attempted 57 URLs and fetched 53 pages. Sampling took up to four URLs per first-level site section, prioritizing shallow URLs. The last URL in lexical order in each group with multiple successfully fetched pages was reserved for held-out extraction. Single-page groups were development examples. Four additional regulation and guideline pages supported the authority-specific extraction checks, using the existing ergonomics holdout.

The sample covers informational content in Claims, Insurance, Health & Safety, Law & Policy, Review & Appeal, and provider and audience sections. It emphasizes landing pages, so deeper resource types and sparsely represented sections still need coverage review before the ontology is approved.

The [sample manifest](../tests/fixtures/site-ontology-sample.json) records the page URLs, split assignments, and content hashes used for review.

## Source classification and authority

| Source | Treatment |
| --- | --- |
| OHS Regulation | Apply the existing provision and editorial-note validation. Record the originating provision and retain conditions and exceptions. |
| OHS Guidelines | Classify explanatory text as guidance. A marked quotation needs a matching excerpt in the originating regulation. |
| OHS Policies | Retain policy provenance and distinguish it from regulation and guidance. |
| Claims, Insurance, Review & Appeal, and provider pages | Extract informational relationships tied to source passages. Keep eligibility and procedural conditions. Treat obligations and authority-sensitive statements as requiring individual review. |
| Forms, resources, and other public pages | Preserve source provenance. Extract evidenced document, topic, organization, and service relationships. |

The URL classification identifies the source page family. The regulatory quote role and originating provision come from the ingested chunk and undergo separate validation in the OHS extractor.

## Review examples

| Source page | Expected representation |
| --- | --- |
| [Need coverage?](https://www.worksafebc.com/en/insurance/need-coverage) | WorkSafeBC as an `Organization` providing a `Coverage`, supported by the passage describing WorkSafeBC insurance. |
| [Review status](https://www.worksafebc.com/en/review-appeal/check-status) | Review status as a `Service` available through a `ServiceChannel`. Preserve the distinction between the account-based route and the application that works without a login. |
| [Return to work](https://www.worksafebc.com/en/claims/return-to-work) | Alternate tasks and modified schedules are described as possible return-to-work arrangements. Preserve that conditional wording in the statement. |
| [OHS Regulation Part 4](https://www.worksafebc.com/en/law-policy/occupational-health-safety/searchable-ohs-regulation/ohs-regulation/part-04-general-conditions) | A working-alone statement links to a workplace role through `hasActor` and an action through `hasAction`. Retain conditions and exceptions from the provision. |

## Reproduce the extraction checks

The local run inputs and results are under `.venv/site-ontology-inventory`. Use fresh output filenames when rerunning.

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m semantica_ke.site_ontology --documents .venv/site-ontology-inventory/sample.jsonl --output .venv/site-ontology-inventory/discovery-rerun.jsonl
rtk proxy .\.venv\Scripts\python.exe -B -m semantica_ke.site_ontology --documents .venv/site-ontology-inventory/sample.jsonl --ontology semantica_ke/site_vocabulary.ttl --output .venv/site-ontology-inventory/holdout-rerun.jsonl
rtk proxy .\.venv\Scripts\python.exe -B -m semantica_ke.ohs_discovery --documents .venv/site-ontology-inventory/authority.jsonl --ontology semantica_ke/site_vocabulary.ttl --model gpt-4.1-mini --limit 4 --holdout --output .venv/site-ontology-inventory/authority-holdout-rerun.jsonl
```

`needs_review` means an exact excerpt was found and, for constrained extraction, the predicate and endpoint types passed the schema checks. Reviewers still need to check that the excerpt supports the relationship and that qualifications and authority were preserved.

## Results and approval status

| Pass | Candidates | Passed automated checks | Rejected |
| --- | ---: | ---: | ---: |
| Cross-site discovery, 39 development pages | 101 | 84 | 17 |
| Constrained extraction, 14 held-out pages | 35 | 20 | 15 |
| Regulation and guideline development, 4 chunks | 18 | 4 | 14 |
| Ergonomics holdout, 4 chunks | 5 | 0 | 5 |
| Ergonomics holdout with the original pilot vocabulary, same 4 chunks | 7 | 0 | 7 |

The constrained pass surfaced unsupported organization-to-organization relationships, incorrect endpoint types on provider and insurance pages, and excerpts that failed exact matching. On the ergonomics holdout, two regulation candidates omitted the source role and three guideline quotations failed the originating-provision check. The pilot-vocabulary comparison reproduced both failure categories and also rejected one unsupported excerpt. Keep the draft out of full-site publication until a reviewer has checked coverage and a fresh authority holdout yields reviewable facts.
