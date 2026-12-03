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

`KGKKnowledgeProvider` accepts a **host-issued KGK namespace scope**, never an unrestricted kernel.
The host owns namespace registration and durable storage. MAP does not construct either in Core.
Custom knowledge providers implement the same `promote` and `search` methods.

## Persistent host setup

```python
from kgk import KnowledgeGraphKernel, Namespace
from map_runtime.knowledge import KGKKnowledgeProvider

kernel = KnowledgeGraphKernel.persistent("knowledge.db")
kernel.register_namespace(Namespace(id="map", parent_id="global"))
kernel.register_namespace(Namespace(id="map.session-id", parent_id="map"))
provider = KGKKnowledgeProvider(kernel.scope("map.session-id", actor="map-host"))
# Host closes kernel after all provider work has finished.
```

The existing promotion policy chooses `map.<session_id>`. The host registers that namespace durably
before constructing its provider. This preserves session isolation; a provider can read deliberately
inherited MAP/global knowledge but cannot promote into a parent or sibling namespace. A host needing
a different knowledge lifetime must explicitly choose its namespace/promotion policy, rather than
letting the adapter broaden its own access. The adapter rejects a promotion outside its granted
namespace. Both hybrid search and statement hydration go through the restricted scope.

This changes the reference adapter constructor from a raw kernel to its scope. Refresh the KGK
installation in consumer environments and confirm the implementation being imported; stale installed
top-level KGK modules do not acquire source repairs just because a sibling checkout changed.

## Local verification

The integration was verified against the real `E:\ai\kgk` v1.0 API under Python 3.12 using an isolated,
in-memory kernel. No KGK database or repository file was changed.

That is historical evidence. AUD-03 adds `tests/test_kgk_integration.py`: a current real-KGK persistent
composition, foreign-project sentinel exclusion, denied cross-namespace promotion, provenance/model
retention, and retrieval after restart. It uses disposable knowledge and is optional when KGK is absent;
release/integration verification must run it with real current KGK and report whether it ran or skipped.
The MAP core suite must still pass without installing KGK. No device or model-provider requalification
is claimed by this adapter change.
