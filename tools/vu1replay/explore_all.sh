#!/bin/sh
# Branch exploration of a set of VU1 dumps in a row (Git Bash). The (block, direction) pairs already
# explored carry over from one dump to the next, so each flip runs once. Writes, per dump:
#   rec_<dump>.txt       recording of the flipped paths (merge it with merge_recordings.py)
#   runs_<dump>.txt      the flipped runs (input of --explore-check, see check_dumps.sh)
#   explored_<dump>.txt  explored pairs (pass the last one with --explored-in to explore a new dump)
# usage: explore_all.sh <vu1replay.exe> <out dir> [depth (default 2)]
# environment: DUMPS (folder with the vu1dump_<name> dumps of PS2X_VU1_DUMP, default build),
# NAMES (the dumps, in order)
exe=$1
out=$2
depth=${3:-2}
dumps=${DUMPS:-build}
names=${NAMES:-combat game menu sqrtfix air air2 air3}
mkdir -p "$out"
export PS2X_VU1_COMPILED=0
prev=
for d in $names; do
  in=
  [ -n "$prev" ] && in="--explored-in $out/explored_$prev.txt"
  PS2X_VU1_RECORD="$out/rec_$d.txt" "$exe" "$dumps/vu1dump_$d" --explore "$out/runs_$d.txt" \
    --depth "$depth" --mask-status $in --explored-out "$out/explored_$d.txt" > "$out/explore_$d.log" 2>&1
  echo "$d: exit $? $(grep -v '^\[vu1\]' "$out/explore_$d.log" | tail -1 | cut -c1-120)"
  prev=$d
done
