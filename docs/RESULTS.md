# Results (Verilator 5.020, stand-in AXI DRAM with fixed 30-cycle read / write-response latency, cycle = 15 ns)

All numbers use the Lab09 `QME_v5` RTL as the DUT (the TA's design was not available). The coverage run must finish within
12 000 000 ns = 800 000 cycles.

## Three versions of the pattern (the "performance" of this lab is the simulation time of the coverage run)

| version | idea | commands | cycles | sim time | vs V1 |
|---|---|---|---|---|---|
| V1 `versions/v1_greedy` | de-Bruijn action tour (every one of the 16 transitions exactly 200×) + coverage-directed greedy parameters | 4101 | 492 753 | 7.39 ms | – |
| V2 `versions/v2_neutral_queries` | V1 + mutation-guided prefix; every Query that does not feed an unfinished bin becomes a *Team_Warn* query (zero AXI, never writes the DRAM, so the rest of the sequence is untouched) | 4112 | 472 446 | 7.09 ms | −4.1 % |
| V3 `versions/v3_cost_aware` = `Exercise/00_TESTBED` | V2 + cost-aware planning: a Match that feeds no needed bin becomes a Team_Warn match, Training prefers the cheaper Exp_Warn outcome, Build prefers Roster_Warn (no write-back) | 4119 | **435 832** | **6.54 ms** | **−11.6 %** |

Why this is close to the floor: 84 cross bins × 20 force 1680 Trainings; the 16 transitions × 200 force ≥ 800 Build / Match / Query each;
36 Match bins × 20 force 720 real Matches (≈ 49 % of the time, 14 reads + 15 writes each). The rest of the time is the DUT's AXI latency.
The pattern controls only (a) how many commands, (b) which cheap alternative a spare command uses, (c) the spacing of the input valids
(distance 3 — the smallest value that is legal under both readings of "2~5").

Same patterns on the Lab09 `QME_v1` RTL: V1 518 016, V2 497 118, V3 458 799 cycles (same ordering).

## Coverage
`[SHADOW-COV] bins=319 missing=0` for every version (shadow counters in `CHECKER.sv` count exactly the bins of the ten cover groups),
and an independent replay with a second golden model (`model/gen_final.py`) also reports 0 missing bins.
The `covergroup` text itself could not be compiled here (Verilator has no covergroups): please run `./00_run_cov` and look at
`Coverage_Summary.log`.

## Regression
* `QME_v1 … QME_v5` (five independent RTL designs): `Congratulations`, no assertion, no DRAM protocol problem.
* Stressed DRAM (random READY, reordering, W/AR/AW stalls, gaps, latency 7): `Congratulations` for v1, v3, v5.

## Mutation testing (`sim_env/mutants/`, results in `docs/mutation_results.txt`) — final pattern, **76 / 82**
* 14 assertions: every one is hit by at least one injected violation, with the right number
  (output-side mutants through a wrapper around the DUT, input-side violations through test hooks that are stripped from the delivered PATTERN).
* 36 functional mutants of the QME (Build tie-breaking, pool thresholds, Training formulas, Exp thresholds, LFSR, catch thresholds,
  interference, goals, draw update, saturation flag, DOY, Query 90/91 and wrap, pair index, Option_Warn …): 30 detected.
  Not detected: the three pool-threshold mutants (`>=4096` vs `>4096`) — they need a Build whose roster hinges on a player with exactly 4096,
  which would require freezing the pools of a team and would destroy the "every player is a starter once" bins; one rare tie rule
  (K*==S* with equal option totals); two *equivalent* mutants (seed 0 and `>=` vs `>` goals give identical observable behaviour).
