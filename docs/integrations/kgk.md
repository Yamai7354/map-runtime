# KGK Knowledge Provider

KGK is MAP's default and reference `KnowledgeProvider`, while remaining outside MAP Core.

## Boundary

- MAP's SQLite `EventStore` owns operational observations, correlation records, and session history.
- KGK receives selected durable meaning only after `PromotionPolicy` approves an event.
- Raw frames, audio chunks, screenshots, health events, serial heartbeats, and low-confidence noise are denied.
- Every promoted statement retains MAP event IDs, evidence references, observation time, confidence,
  correlation metadata, and any producing model/version.
- KGK stores promoted assertions as hypotheses. It remains responsible for epistemic resolution,
  lineage, soft retraction, consolidation, temporal queries, and durable retrieval.

`KGKKnowledgeProvider` accepts an initialized KGK kernel instead of importing or constructing one in
MAP Core. Applications may use KGK's in-memory stores, SQLite stores, or another configured KGK composition.
Custom knowledge providers implement the same `promote` and `search` methods.

## Local verification

The integration was verified against the real `E:\ai\kgk` v1.0 API under Python 3.12 using an isolated,
in-memory kernel. No KGK database or repository file was changed.
