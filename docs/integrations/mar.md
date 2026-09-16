# MAR Reasoning Integration

MAP supplies structured context; MAR owns reasoning, orchestration, tools, policies, and execution.

`MultimodalContextAssembler` packages the triggering event, nearby observations, evidence references,
source health, relevant KGK results, uncertainty, missing streams, and current sensory-attention state.
It does not choose an action or infer agent-specific meaning.

`MARReasoningConsumer` translates that bundle into MAR's real `RunRequest` contract and returns the
terminal status, output, diagnostics, and any structured evidence-expansion requests. MAR may request:

- a wider time window;
- a camera/screen region of interest;
- selected nearby streams.

`EvidenceExpander` answers those requests through MAP's SQLite event ledger and filesystem MediaStore.
Expansion remains bounded and read-only.

The adapter was verified against the real local `E:\ai\mar` package under Python 3.12. MAR's existing
modified/untracked files were not touched.
