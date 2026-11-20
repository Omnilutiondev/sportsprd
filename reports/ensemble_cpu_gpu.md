# CPU + GPU ensemble

Blend weight tuned on validation; test seasons untouched. Delta CI is the
blended model minus the CPU model on the same test events.

| Sport | Method | Weight | CPU LL | GPU LL | Blend LL | Δ vs CPU CI95 | Blend acc |
|---|---|---:|---:|---:|---:|---|---:|
| soccer | linear | 0.55 | 0.6331 | 0.6341 | 0.6331 | [-0.0004, 0.0005] | 0.6376 |
| baseball | logit | 0.55 | 0.6794 | 0.6798 | 0.6794 | [-0.0007, 0.0007] | 0.5662 |
| americanfootball | linear | 0.0 | 0.6259 | 0.628 | 0.6259 | [0.0, 0.0] | 0.6495 |
| basketball | logit | 0.55 | 0.6078 | 0.6053 | 0.6058 | [-0.0038, -0.0006] | 0.6732 |
| rugby | logit | 0.5 | 0.5459 | 0.5333 | 0.5351 | [-0.0146, -0.0069] | 0.7386 |
| handball | linear | 0.0 | 0.5594 | 0.5619 | 0.5594 | [0.0, 0.0] | 0.6978 |
| hockey | linear | 0.55 | 0.6704 | 0.6727 | 0.671 | [-0.0007, 0.0019] | 0.5822 |
| tennis | logit | 0.6 | 0.6238 | 0.6253 | 0.6236 | [-0.0013, 0.0009] | 0.6424 |
| volleyball | linear | 0.55 | 0.5308 | 0.5387 | 0.5299 | [-0.0039, 0.002] | 0.7242 |
| esports_dota2 | linear | 0.5 | 0.6602 | 0.6702 | 0.6641 | [0.0014, 0.0067] | 0.6083 |
| esports_cs2 | logit | 0.8 | 0.6539 | 0.6574 | 0.6555 | [-0.0011, 0.0041] | 0.6165 |
| esports_lol | logit | 0.4 | 0.6494 | 0.6227 | 0.6352 | [-0.019, -0.0095] | 0.6662 |
