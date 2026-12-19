# EGT-17 measurement kernel: CPU draft only

This non-launching candidate never loads a model or starts a subprocess. It
accepts a previously loaded frozen GPU model and observes one predetermined
public integer-token prompt without decoding or logging model output. It returns
only numeric token, time and peak metrics. CPU mocks cover early denials only.
This is not a live measurement or an authorization to call the function.

A reviewed launcher remains necessary before any call: independently pin and
verify this source and imports, bind model index path to the verified model root,
check every model file and runtime lock before importing ML libraries, validate
fresh phase authorization and proof against the same lease and live hardware,
enforce owned process-group watchdog and resource limits, load/reload model and
validate a complete #129 receipt with same proof. No real model or GPU execution
is permitted until EGT-07 and resource gates pass. Tests do not establish GPU
behavior, model-output shape, or watchdog correctness.
