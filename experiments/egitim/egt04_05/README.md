# EGT-04/05 preliminary harness

Issue #85. CPU preparation only. EGT-02/18 independent verifier and sealed
panel acceptance are open. No generated code is executed by these modules.

training_example and dev_example accept exact EGT-01 manifest-matching rows of their respective split and stores immutable fixture
ID, split, family, lineage, source hash and revision as metadata separate from
model input. eval_prompt accepts only id, instruction and before: unknown fields
including expected output, test or oracle are rejected. The verifier contract
will pass only fixed status cargo_check_failed to PromptSession.repair; no arbitrary
diagnostic text or behavioral result is accepted by the repair API. The future
bridge must enforce this separation independently.

encode checks token-level prefix parity, pad/EOS, terminal EOS, BOS, no
truncation, and reserves 384 output tokens for each prompt including repair.
collate masks prompt/padding. Both branches require identical prompt/decode.
Bridge action validation, byte atomicity, final observed behavior comparison and
custodian controls remain EGT-02/18 work.

The builder re-renders EGT-01 rows and rejects split mismatch, duplicates, and
train/dev family or lineage overlap. PromptSession permits one repair per
instance; the future orchestrator must maintain one session per task.

sft.build_trainer builds the planned BF16 LoRA trainer, with optional loss-only dev monitoring and no best-checkpoint selection, without calling train or
managing checkpoints. Gate hashes acknowledge previously verified evidence but
do not authenticate it. Caller must verify environment, all gate evidence,
disk and hardware. Full optimizer/sampler checkpoint bridge and fresh-process
restore parity require EGT-07 real GPU tests.

Tokenizer load uses fix_mistral_regex=False in both branches. The published
tokenizer includes <pad> at 10 but leaves pad_token unset; configure_tokenizer
verifies the existing vocabulary before assigning it. No token is added. False preserves the serialized regex; native Tekken parity is unproven.

The shared tokenizer loader pins regex=False and checks public empty, Latin,
Turkish, and Japanese token-ID vectors recorded from the 1dd71e0 CI run.
These vectors establish reproducibility only, not native Tekken parity.
