# Readiness preparation — CPU-only

`batch_prepare.prepare` compiles two identical initial prompts per validated release task after an externally supplied authenticating readiness guard and independently trusted release, summary and train-shot digests. It calls only the supplied prompt counter, not a model. Failures expose no prompt or exception text. Mock guard tests demonstrate only control shape, never proof of readiness.

For real operation the caller must independently authenticate EGT-02/07/08/17 proof, source, model and adapter and provide the reviewed `PairedGenerator` as counter and generator. Its `generate` enforces greedy 384-token decoding and EOS; this preparation does not perform or claim inference. Secure custodian transport remains required. This module implements no repair invocation: authorized check-only repair continues through the separate `batch_stage` protocol. No raw panel or behavior oracle belongs in logs, Git or Colab.
