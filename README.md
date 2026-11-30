# Lab10 — Coverage & Assertion (Quidditch Match Engine)

Deliverables (`Exercise/00_TESTBED/`): **`PATTERN.sv`**, **`CHECKER.sv`**, **`dram.dat`**, `filelist.f`.
Everything else (`model/`, `sim_env/`) is the tooling that produced and verified them.

## 1. What the lab asks for, and the whole input → output flow

QME (Lab09) holds three kinds of 128-bit beats in DRAM: *Player Profile* (Attack/Defense/Speed/Exp), *Team Context*
(the 7 starters) and *Pair Record* (result, date, score of the latest match of an ordered (Home, Away) pair).
A command is a few one-cycle input valids (`action`, `date`, `team`, `option`), the DUT talks AXI4 to the DRAM and finally
raises `out_valid` for exactly one cycle with `complete / warn_msg / out_info`.

| Action | inputs (in order) | what the DUT does | out_info |
|---|---|---|---|
| Build_Team | action, team | read 16 profiles, pick K/S, 2 beaters, 3 chasers, write Team Context | the new Team Context |
| Training | action, team, option{slot,type,mode} | read context, read the player, add Δ with saturation, write back | the new Profile |
| Match | action, date, home, away | read 2 contexts + 14 profiles, goals, Snitch (LFSR seeded by day of year), update 14 players, write them + Pair Record | the new Pair Record |
| Query | action, date, home, away | read the Pair Record, DeltaDays = (DOY(today) − DOY(record)) mod 365, > 90 → Date_Warn | Table 5 |

Worked example (the spec's, reproduced bit-exactly by `model/test_model.py`): 3/1, Home = 0, Away = 1, TeamAttack 40000 / 20000,
TeamDefense 50000 / 30000 → goals 8 : 1, seed = 60 ^ 0 ^ 4 = 0x38, r1 = 0x71 (no catch for Home), r2 = 0xE2 (Away catches)
→ result "Away wins", ScoreHome 80, ScoreAway 160.

## 2. How the pattern is built

* **Golden model** (`model/qme_model.py`) and a second, independently written one (Lab09's) agree on 30 000 random commands
  including edge values (`model/diff_test.py`). The SystemVerilog golden model inside `PATTERN.sv` is a third port of it.
* **Command list** — the lower bound is fixed by the coverage goals: 84 cross bins × 20 = **1680 Training**, and the 16 action
  transitions × 200 force ≥ 800 Build, Match and Query each → **≈ 4100 commands**. The action order is a de-Bruijn tour
  (every transition exactly 200×). Parameters are chosen by a coverage-directed planner (`model/plan3.py`) that also keeps
  45 Python *mutants* of the QME alive in lock-step and prefers commands that tell a mutant from the golden model.
* The table is embedded in `PATTERN.sv` (no file reading except `dram.dat`); the pattern computes every expected value itself.
* **Checks in PATTERN**: `out_valid/complete/warn_msg/out_info` of every command, latency ≤ 2500, no AR/AW handshake before the last input
  valid (prefetch), no AXI traffic at all for Team_Warn/Option_Warn, final comparison of the *whole* DRAM (image rebuilt from the AXI write
  traffic, so no hierarchical reference into the TA's DRAM is needed). First mismatch → `Wrong Answer` + `$finish`; success → `Congratulations`.

## 3. CHECKER
Ten cover groups (items 1–10 of the spec; `option.at_least` as required) and 14 assertions, each printing
`Assertion X is violated` and stopping at the first violation. Verilator has no `covergroup`, so the same bins are also
counted by shadow counters (`[SHADOW-COV] bins=319 missing=0`); the covergroup text itself could not be compiled here.

## 4. Verification done here (Verilator 5.020, stand-in DRAM with 30/30 latency)
Details in `docs/RESULTS.md`. Headline: coverage 319/319 bins, five independent QME RTLs pass, 76/82 injected faults caught
(all 14 assertions exercised), coverage run = **435 832 cycles = 6.54 ms** (limit 12 ms). Three pattern versions are kept in `versions/`.

Reproduce:
```bash
python3 model/test_model.py ; python3 model/diff_test.py          # golden model vs the spec example and vs Lab09's model
python3 model/gen_final.py v3 757 2 3                             # plan + independent coverage check + write PATTERN.sv/dram.dat
CHK=1 sim_env/run.sh sim_env/dut/QME_v5.sv +STATS=1               # simulate (prints Congratulations, [SHADOW-COV], STATS)
python3 sim_env/mutants/make.py && python3 sim_env/mutants/run_all.py   # mutation suite (about 25 minutes)
```

## 5. What is confirmed against the TA's files, and what is still an assumption
Confirmed with the TA's `INF.sv`, `Usertype.sv`, `TESTBED.sv`, `message.txt` (copies in `sim_env/ta/`, the whole flow is simulated with them):
* checker module is **`CHECKER`** with the `INF.CHECKER` modport, pattern is `PATTERN(.clk, .inf)`; `rst_n` is driven by the pattern.
* `dram.dat` lives in **`00_TESTBED/DRAM/dram.dat`** (the pattern also tries a few other places and `+DRAM_FILE=`).
* all messages are exactly those of `message.txt`; the TA's TESTBED itself prints `COVERAGE TIME 6537518 ns : within the 12000000 ns limit`.

Still assumptions (files I did not have): the TA's `pseudo_DRAM.sv` (I use a stand-in with the same parameters, latency 30/30 fixed;
its `DRAM_STRICT` checks are unknown), `TA_QME.sv`/`TA_PATTERN.sv`, the `01_RTL` scripts and `filelist.f`.
* Input spacing: the pattern uses distance 3 (valid at t, next valid at t+3) — legal under both readings of "2~5". The checker accepts 2..6.
* Latency is applied as `K − c − 1 ≤ 2500`.
* The `covergroup` text could not be compiled here (Verilator has none): run `./00_run_cov` and read `Coverage_Summary.log`.
