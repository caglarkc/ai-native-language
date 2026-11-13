# Observed run, 2026-11-13

Harness commit `8394430` ran exactly one request per arm against the NVIDIA free endpoint; no retry or GPU. The public original failed the independent oracle in preflight (3.193 s). Both responses finished with `stop`, but neither was applied or compiled because proposal validation rejected them. The model returned a diff containing the publicly disclosed `Integer.compare` change, but its hunk location and counts do not match the original and exact-preimage application rejected it. The graph response was a graph object without the required `base_revision`, `kind`, and `program` proposal wrapper.

**Protocol defect:** the graph output instruction referred to a `replaceProgram` proposal without enumerating the wrapper fields after the shared schema's opening example had been removed. Therefore this run does not establish whether the model would have produced a valid graph proposal with an explicit wrapper. This defect does not justify altering or retrying either recorded response. The corrected prompt is for a future separately authorized experiment only. The two outcomes cannot support a comparative superiority claim.

| Arm | Status | Input tokens | Output tokens | Total tokens | Model wall | Total wall |
|---|---|---:|---:|---:|---:|---:|
| Source diff | invalid proposal | 2,201 | 76 | 2,277 | 1.685 s | 1.692 s |
| PXP2 with source scaffold | invalid proposal | 2,225 | 1,507 | 3,732 | 7.592 s | 7.595 s |

Provider usage reported zero cached and reasoning tokens for both. Input counts differ because the output-format instructions differ; both arms had the same source and issue context and token limits. Application time on rejection was not separately recorded: total wall includes it. Compilation and test time for model outputs is not applicable, since neither was accepted. Experiment wall including preflight was 12.481 s. Account billing and free-credit status were not measured; the free endpoint is a provider catalog statement.

Task-owned `.agent-local/eo68-benchmark/experiment-634fd61c28cb510a/` preserves public request/response and original binary graph artifacts with no credential or authorization headers. Manifest SHA-256 `1ee2febb5675950f38af2227203ffb8d7d2ed8b298a5eb0e1b17bbf4317d872c`; diff response `8b9a681a24b088684b54333ce219be246f245a7f837aa2ef8654f5d9d6b3dcfc`; graph response `53fc11814e474f3bc2b56cf6b16c8f044b1fb246003a44062d802f827fd02711`; preflight `ddd2b1431f735e9616449f17edb8f846558abd5ab6a19380cc4e131df41a9cdb`. The original PXP2 graph in each arm has SHA-256 `0c077d006baaaa9d8ba29f57a5ee926c32ce1d0e1b7802a7c1001930ed366164`. FIFO cleanup was observed.

Before the real run, 11 local tests passed, including baseline failure and trusted test-only correct diff and PXP2 implementations against real `Edge` and the independent oracle; these controls are not model results. Graph integration retains the original source scaffold (`source_fallback=true`), uses a compile stub for the unused import, and is not a full upstream build, full P representation, F02 round trip, or G03 acceptance. The issue itself publicly reveals the solution and may have contaminated model training.
