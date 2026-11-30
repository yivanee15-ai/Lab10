#!/bin/bash
# usage: sim_env/run.sh <dut.sv> [plusargs...]
# Mimics the TA's directory layout (00_TESTBED / 01_RTL) and uses the TA's TESTBED.sv, INF.sv, Usertype.sv (sim_env/ta).
# env: PAT=<dir holding PATTERN.sv and DRAM/dram.dat (or dram.dat)>   MODE=COV (default) | RTL
set -e
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(dirname $HERE)
DUT=$(readlink -f "$1"); shift
PAT=${PAT:-$ROOT/Exercise/00_TESTBED}; MODE=${MODE:-COV}
TAG=$(basename "$DUT" .sv)_$(echo "$PAT$MODE$DEFS" | md5sum | cut -c1-6)
B=/tmp/lab10_build/$TAG; mkdir -p $B/00_TESTBED/DRAM $B/01_RTL
cp $HERE/ta/INF.sv $HERE/ta/Usertype.sv $HERE/pseudo_DRAM.sv $B/00_TESTBED/
sed '/fsdb/d' $HERE/ta/TESTBED.sv > $B/00_TESTBED/TESTBED.sv          # Verilator has no FSDB dumper
cp $PAT/PATTERN.sv $B/00_TESTBED/
[ -f $PAT/CHECKER.sv ] && cp $PAT/CHECKER.sv $B/00_TESTBED/ || cp $ROOT/Exercise/00_TESTBED/CHECKER.sv $B/00_TESTBED/
if [ -f $PAT/DRAM/dram.dat ]; then cp $PAT/DRAM/dram.dat $B/00_TESTBED/DRAM/dram.dat; else cp $PAT/dram.dat $B/00_TESTBED/DRAM/dram.dat; fi
cp "$DUT" $B/01_RTL/QME.sv; cp "$DUT" $B/01_RTL/TA_QME.sv
DEF="-D$MODE"; for d in $DEFS; do DEF="$DEF -D$d"; done
NEW=$(find $B/00_TESTBED $B/01_RTL -newer $B/Vtb -type f 2>/dev/null | head -1)
if [ ! -x $B/Vtb ] || [ -n "$REBUILD" ] || [ -n "$NEW" ]; then
  (cd $B/01_RTL && verilator --binary --timing --assert -Wno-fatal -Wno-ENUMVALUE -Wno-lint -Wno-style --top-module TESTBED -Mdir $B/obj \
     -I$B/00_TESTBED -I$B/01_RTL $B/00_TESTBED/TESTBED.sv $DEF -o ../Vtb --x-assign 0 --x-initial 0 > $B/build.log 2>&1) || { tail -30 $B/build.log; exit 1; }
fi
cd $B/01_RTL && $B/Vtb "$@"
