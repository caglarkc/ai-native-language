# EGT-07 synthetic warmup witness correction

Issue #113. The registered four-update synthetic run uses linear warmup for
four updates, with AdamW learning rate 1e-4. The pinned Trainer/PyTorch scheduler
starts at zero before the first optimizer call. Expected learning rates at the
four optimizer calls are 0, 0.000025, 0.00005, and 0.000075. The first call
must preserve every adapter parameter while its B backward is finite and
nonzero; the first effective update is the second call and must change B. The
third call must demonstrate a finite/nonzero A backward and an A parameter
change. Frozen backbone gradients remain None. This does not change the recipe.

The two-update interruption prefix records both actual rates and changes and is
validated before resume. The resumed third call provides the A witness; final
four-update transcript and continuous/resume parity remain mandatory.
No-warmup tests cover the different order where the first call is effective;
they do not authorize changing the registered warmup. Unit tests use CPU fakes.
No real model, Trainer, optimizer, GPU, restore, fit or EGT-07 result is claimed.

Sources: [Transformers 4.57.6 scheduler](https://github.com/huggingface/transformers/blob/v4.57.6/src/transformers/optimization.py),
[PyTorch 2.8 scheduler](https://github.com/pytorch/pytorch/blob/v2.8.0/torch/optim/lr_scheduler.py).
