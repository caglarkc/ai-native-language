# Observed run, 2026-11-13

Harness commit `8394430` ran exactly one request per arm against the NVIDIA free endpoint; no retry or GPU. The public original failed the independent oracle in preflight (3.193 s). Both responses finished with `stop`, but neither was applied or compiled because proposal validation rejected them. The model returned a diff containing the publicly disclosed `Integer.compare` change, but its hunk location and counts do not match the original and exact-preimage application rejected it. The graph response was a graph object without the required `base_revision`, `kind`, and `program` proposal wrapper.

**Protocol defect:** the graph output instruction referred to a `replaceProgram` proposal without enumerating the wrapper fields after the shared schema's opening example had been removed. Therefore this run does not establish whether the model would have produced a valid graph proposal with an explicit wrapper. This defect does not justify altering or retrying either recorded response. The corrected prompt was used only in the separately authorized second experiment described below. The two outcomes cannot support a comparative superiority claim.

| Arm | Status | Input tokens | Output tokens | Total tokens | Model wall | Total wall |
|---|---|---:|---:|---:|---:|---:|
| Source diff | invalid proposal | 2,201 | 76 | 2,277 | 1.685 s | 1.692 s |
| PXP2 with source scaffold | invalid proposal | 2,225 | 1,507 | 3,732 | 7.592 s | 7.595 s |

Provider usage reported zero cached and reasoning tokens for both. Input counts differ because the output-format instructions differ; both arms had the same source and issue context and token limits. Application time on rejection was not separately recorded: total wall includes it. Compilation and test time for model outputs is not applicable, since neither was accepted. Experiment wall including preflight was 12.481 s. Account billing and free-credit status were not measured; the free endpoint is a provider catalog statement.

Task-owned `.agent-local/eo68-benchmark/experiment-634fd61c28cb510a/` preserves public request/response and original binary graph artifacts with no credential or authorization headers. Manifest SHA-256 `1ee2febb5675950f38af2227203ffb8d7d2ed8b298a5eb0e1b17bbf4317d872c`; diff response `8b9a681a24b088684b54333ce219be246f245a7f837aa2ef8654f5d9d6b3dcfc`; graph response `53fc11814e474f3bc2b56cf6b16c8f044b1fb246003a44062d802f827fd02711`; preflight `ddd2b1431f735e9616449f17edb8f846558abd5ab6a19380cc4e131df41a9cdb`. The original PXP2 graph in each arm has SHA-256 `0c077d006baaaa9d8ba29f57a5ee926c32ce1d0e1b7802a7c1001930ed366164`. FIFO cleanup was observed.

Before the real run, 11 local tests passed, including baseline failure and trusted test-only correct diff and PXP2 implementations against real `Edge` and the independent oracle; these controls are not model results. Graph integration retains the original source scaffold (`source_fallback=true`), uses a compile stub for the unused import, and is not a full upstream build, full P representation, F02 round trip, or G03 acceptance. The issue itself publicly reveals the solution and may have contaminated model training.

## Second controlled run

With the output format instructions clarified in harness commit `967436a`, the same public inputs, task, model, limits, arm order, oracle and no-repair budget were used for one additional call per arm. The original baseline again failed as expected (preflight 1.957 s). Both responses finished with `stop` and both proposals were rejected before candidate compilation:

| Arm | Rejection | Input tokens | Output tokens | Total tokens | Model wall | Total wall |
|---|---|---:|---:|---:|---:|---:|
| Source diff | hunk line/preimage mismatch | 2,242 | 77 | 2,319 | 2.609 s | 2.614 s |
| PXP2 with source scaffold | invalid JSON syntax | 2,302 | 1,539 | 3,841 | 9.352 s | 9.353 s |

The diff claims the hunk begins at line 118 but its context belongs around line 131; this harness requires exact locations and does not silently relocate a patch. The graph now includes the requested proposal wrapper but its JSON parser reports an expected comma at character 1,431 (zero-based). Neither was repaired or retried and no model output was compiled. Rejection application time is included in total wall but was not measured separately.

Across both runs: 8,970 prompt, 3,199 completion, and 12,169 total tokens reported; zero reported cached/reasoning tokens. Total experiment wall including both preflights is 26.407 s; this excludes waiting for the credential handoffs. Actual account billing remains unknown. All four responses, including the first protocol-defective run, remain part of the result. The second task-owned manifest at `.agent-local/eo68-benchmark/experiment-9a21a1381adc8513/manifest.json` has SHA-256 `f365bc225dbbb9aa9843d4391252d1d0b02d2798fb1c12d42cc7ae55c0324352`; its source response SHA-256 is `081aa226be74d7138aa3ec055da9e915812b626827aa60150b48fa4e45d78e33`, and graph response SHA-256 is `e4136bd854b0f80a5223728aedbca9a9d718b2584e21368629dd381f96fbfff0`. The second FIFO was cleaned. Twelve local tests passed with the corrected protocol, including a mock graph request and actual Java oracle; mock output is not a model result.

Across both requests per arm:

| Arm | Prompt | Completion | Total | Reasoning | Cached | Arm wall | Accepted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Diff | 4,443 | 153 | 4,596 | 0 | 0 | 4.307 s | 0/2 |
| PXP2 + source scaffold | 4,527 | 3,046 | 7,573 | 0 | 0 | 16.947 s | 0/2 |

Wall sums use unrounded manifest values (the sums of rounded table entries can differ by 0.001 s). The two baseline preflights together took 5.149 s and are included in the 26.407 s total experiment wall above, along with other experiment overhead. Both arms had 0 accepted proposals out of 2 requests; neither produced a compiled model candidate. Cost or time per success is undefined. No performance percentage or general preference is inferred from failed proposals.

Independent agent review of `abf96b7ca4fb07c4b37aa835229bcbee0525eb9e` passed 12 tests and checked source provenance, preserved responses and reported usage, the Java oracle, and the totals above. The agent identified the trailing-LF provenance clarification now made in the protocol. This is attributed agent review, not human approval; it does not change the experiment outcomes or establish G03 acceptance.
