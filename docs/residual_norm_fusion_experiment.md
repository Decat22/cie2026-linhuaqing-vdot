# Residual addition and RMSNorm fusion experiment

## Motivation

Transformer blocks commonly add a residual and then normalize the updated
residual. Fusing those operations can reduce intermediate memory traffic. This
is a standard optimization direction in transformer kernels. The
[FlashAttention project](https://github.com/Dao-AILab/flash-attention) applies
IO-aware fusion to reduce intermediate memory traffic, and the open source
[fused-kernels-llm project](https://github.com/wojciech-wais/fused-kernels-llm)
includes a fused residual/RMSNorm operation. These projects motivate measuring
the fusion; their GPU results do not predict performance on this RVV target.

## Candidate and reference

`residual_norm_fused.S` adds each INT32 projection result to its INT16 residual,
clips to the reference range, and accumulates the squares of the updated
residual values in the same loop. The reference path invokes
`cie_residual64` and `cie_sum_sq64` separately. Both paths then use the same
RMS calculation and `cie_scale64` operation. `residual_norm_test.c` compares
the residual and normalized outputs element by element.

## Simulation result

The complete microbenchmark log reports reference first, then candidate:

```text
RESNORM 4017 4214
RESNORM_PASS
HIT GOOD TRAP
```

The fused candidate took 4,214 cycles versus 4,017 for the reference, so it is
about 4.9% slower in this run (197 / 4,017). The residual and normalized output
comparisons passed, and the simulator reached GOOD TRAP. The candidate is kept
as an isolated experiment and will not be integrated into the model path based
on this result.

## Decision

The measured candidate regresses, so keep it out of the main path. The
standalone test remains useful if its implementation is revised or the target
microarchitecture changes.
