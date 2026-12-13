#!/bin/sh
# Compiled VU1 blocks against the interpreter on a set of VU1 dumps (Git Bash):
#  - vu1replay --hash --mask-status, compared with $REFS/interp_<dump>.txt (the hashes of an
#    interpreter-only run: PS2X_VU1_COMPILED=0 vu1replay <dump> --hash <file> --mask-status);
#  - with a runs dir (runs_<dump>.txt from explore_all.sh), also --explore-check of the flipped runs.
# mode: normal = image keys first, then the content table; force = every lookup through the
# content table (PS2X_VU1_CONTENT_KEYS=force); off = no content lookup (PS2X_VU1_CONTENT_KEYS=0).
# usage: check_dumps.sh <vu1replay.exe> <normal|force|off> <out dir> [runs dir]
# environment: DUMPS (folder with the vu1dump_<name> dumps of PS2X_VU1_DUMP, default build),
# REFS (folder with interp_<name>.txt, default build/vu1replay/hash_maskstatus), NAMES (the dumps)
exe=$1
mode=$2
out=$3
runs=$4
dumps=${DUMPS:-build}
refs=${REFS:-build/vu1replay/hash_maskstatus}
names=${NAMES:-combat game menu sqrtfix air air2 air3}
mkdir -p "$out"
case $mode in
  force) export PS2X_VU1_CONTENT_KEYS=force ;;
  off) export PS2X_VU1_CONTENT_KEYS=0 ;;
  *) unset PS2X_VU1_CONTENT_KEYS ;;
esac
for d in $names; do
  "$exe" "$dumps/vu1dump_$d" --hash "$out/$d.txt" --mask-status > "$out/$d.log" 2>&1
  ref=$refs/interp_$d.txt
  diffs=$(diff "$ref" "$out/$d.txt" | grep -c '^>')
  echo "$mode $d: $(wc -l < "$out/$d.txt") lines, $diffs differ; $(grep '^\[compiled\]' "$out/$d.log")"
  if [ -n "$runs" ]; then
    "$exe" "$dumps/vu1dump_$d" --explore-check "$runs/runs_$d.txt" --mask-status > "$out/check_$d.log" 2>&1
    echo "  explore-check: exit $? $(grep -v '^\[vu1\]' "$out/check_$d.log" | tail -2 | tr '\n' ' ')"
  fi
done
