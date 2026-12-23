# EGT-09 CPU candidate

No panel, model, weights or GPU are used. Issue #96. Shot binding must occur before results; caller must supply the EGT-01 canonical manifest and retain its hash. `evaluate` only accepts public task fields and check-only bridge status. A trusted model adapter must prove matched backbone, adapter switching, tokenizer chat-template token counting, strict EGT-04 action validation, and EGT-18 isolation before use. Interfaces are placeholders and do not prove those gates. EGT-02 sealed panel and EGT-08 training remain open. Never log task inputs or raw responses. Each arm receives the same public prompt and fixed shots. One fixed check failure repair is allowed; other errors fail the task. Custodian independently reports opaque paired boolean outcomes and security/integrity flag.

The N=40 pass threshold is b-c >=4, c <=2 and integrity true. Incomplete panel is inconclusive. McNemar exact two-sided and paired Hoeffding 95% interval are descriptive. A production orchestrator must ensure failures are represented as false, task IDs are the precommitted panel, the same arms reach custodian, and independent tests establish the trust boundary. No model evaluation or Qwen permission is implied.

Release descriptor binds 40 unique task IDs and a sealed panel commitment to an independently trusted SHA-256; the custodian owns that digest and validates its link to the sealed panel. Required action-integrity, safety and test gate booleans are explicit. `check_pass` carries the validated action in `private_action` for direct authorized custodian handoff; it is not a final behavioral success. Treat the return object as confidential and never log it. BoundShots is a same-process API guard, not a security boundary; trusted orchestration protects its construction and shot selection before results.

Each custodian-released public task binds exactly one operation kind (`replace_expr` or `replace_fn_body`), relative path, UTF-8 byte span and SHA-256 of the original source. Both arms use the same descriptor. The validator requires exactly one action at that exact location; on repair the check bridge receives a fresh copy of the original snapshot, never the prior edit. The independently trusted custodian must ensure both operation kinds occur across the sealed panel and bind the released task descriptors before results. This remains a CPU contract, not proof of real EGT-18 bridge integration.

Pilot yolu yalnız `src/lib.rs`. Kind alanı bir işlem ve tam snapshot bağlamı doğrulandıktan sonra yalnız bridge manifestinden çıkarılır; task ID, arm ve kind özel devir metadatasındadır. CPU testi iki tür için gerçek EGT-18 `apply_manifest` fonksiyonunu sentetik baytlarla çağırır; guest veya derleme çalıştırmaz.

`generator.PairedGenerator` is a supplied-model adapter with no automatic loading or invocation. `guard` is an externally implemented trusted readiness verifier, not proof by this package. It must establish EGT-02/07/08/17, the final SFT checkpoint and matching BF16 frozen backbone, active adapter, exact tokenizer/template, native device and source hashes before any call; PEFT disable/restore and model output need real target tests. `evaluate` can use the same generator as tokenizer via `count_user_prompt`; action/check bridge and independent custodian remain prerequisites. CPU mocks do not establish model or GPU parity.

The separately reviewed [trusted manager entry](TRUSTED_ENTRY.md) binds a
persisted EGT-08 terminal receipt, completed ledger and checkpoint to an
out-of-band acceptance and a distinct custodian release pin. Its synthetic CPU
fixtures are not live authorization. An external owned worker, independently
authenticated public release and watchdog remain necessary.
