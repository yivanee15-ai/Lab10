#!/bin/bash
# usage: sim_env/run.sh <dut.sv> [plusargs...]      env: CHK=1 -> add CHECKER.sv ; PAT=<dir with PATTERN.sv,dram.dat>
set -e
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(dirname $HERE)
DUT=$(readlink -f "$1"); shift
PAT=${PAT:-$ROOT/Exercise/00_TESTBED}
TAG=$(basename "$DUT" .sv)_$(echo "$PAT$CHK$DEFS" | md5sum | cut -c1-6)
B=/tmp/lab10_build/$TAG; mkdir -p $B/inc
cp $HERE/INF.sv $HERE/Usertype.sv $HERE/pseudo_DRAM.sv $HERE/TESTBED.sv $B/inc/
cp $PAT/PATTERN.sv $B/inc/; [ -f $PAT/CHECKER.sv ] && cp $PAT/CHECKER.sv $B/inc/ || [ -z "$CHK" ] || cp $ROOT/Exercise/00_TESTBED/CHECKER.sv $B/inc/
cp "$DUT" $B/inc/QME.sv
FL="--x-assign 0 --x-initial 0"; DEF=""
[ -n "$CHK" ] && DEF="$DEF -DWITH_CHECKER"
for d in $DEFS; do DEF="$DEF -D$d"; done
if [ ! -x $B/Vtb ] || [ -n "$REBUILD" ] || [ "$DUT" -nt $B/Vtb ] || [ $PAT/PATTERN.sv -nt $B/Vtb ] || [ -n "$CHK" -a $ROOT/Exercise/00_TESTBED/CHECKER.sv -nt $B/Vtb ]; then
  verilator --binary --timing --assert -Wno-fatal -Wno-lint -Wno-style --top-module TESTBED -Mdir $B/obj -I$B/inc $B/inc/TESTBED.sv $DEF -o ../Vtb $FL > $B/build.log 2>&1 || { tail -30 $B/build.log; exit 1; }
fi
$B/Vtb +DRAM_FILE=$PAT/dram.dat +DRAM_R_LATENCY=${RL:-30} +DRAM_B_LATENCY=${BL:-30} +DRAM_FIXED=1 "$@"
