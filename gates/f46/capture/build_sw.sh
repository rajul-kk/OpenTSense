#!/bin/bash
# F46: build the 5 Embench programs removed upstream (gates/f46/sw_probe/src, from embench-1.0 / 1b2731f^) for the
# G81b testbench. Same compiler line, support code and LOCAL_SCALE_FACTOR handling as gates/g81b/build_sw.sh; only the
# source directory differs and the idle program is not built (G109's TT capture already has it).
# Usage (in opentsense:g81b-cc, from the repo root): gates/f46/capture/build_sw.sh <out dir> <scale file or "-" for LSF=1>
set -euo pipefail
OUT=$1; SF=$2
SRC=gates/f46/sw_probe/src; E=gates/g81b/ext/embench-iot; SW=gates/g81b/sw
mkdir -p $OUT; cat /compiler_version.txt > $OUT/compiler.txt
CC="riscv64-unknown-elf-gcc -march=rv32imc_zicsr -mabi=ilp32 -O2 -ffunction-sections -fdata-sections --specs=picolibc.specs -nostartfiles -T $SW/link.ld -Wl,--gc-sections"
hex() {  # elf -> hex from address 0 (as gates/g81b/build_sw.sh)
  riscv64-unknown-elf-objcopy -O binary $1 $1.bin
  python3 - $1.bin $2 <<'P'
import sys
b = open(sys.argv[1], "rb").read(); b += b"\0" * (-len(b) % 4)
with open(sys.argv[2], "w") as f:
    f.write("@0\n")
    for i in range(0, len(b), 4): f.write("%08x\n" % int.from_bytes(b[i:i + 4], "little"))
P
}
for b in cubic minver nbody primecount st; do
  lsf=1
  [ "$SF" != "-" ] && lsf=$(awk -v b=$b '$1==b{print $2}' $SF)
  [ -z "$lsf" ] && { echo "no scale factor for $b"; exit 1; }
  T=$OUT/src/$b; mkdir -p $T; cp $SRC/$b/* $T/
  orig=$(grep -h "define LOCAL_SCALE_FACTOR" $T/*.c | awk '{print $3}' | head -1)
  sed -i "s/^#define LOCAL_SCALE_FACTOR .*/#define LOCAL_SCALE_FACTOR $lsf/" $T/*.c
  [ -n "$orig" ] && grep -qh "^#define LOCAL_SCALE_FACTOR $lsf\s*$" $T/*.c || { echo "LOCAL_SCALE_FACTOR not set for $b"; exit 1; }
  $CC -DHAVE_BOARDSUPPORT_H -DGLOBAL_SCALE_FACTOR=1 -DWARMUP_HEAT=0 -I$SW -I$E/support -I$T \
    $SW/crt0.S $SW/board.c $E/support/main.c $E/support/beebsc.c $T/*.c -lm -lc -lgcc -o $OUT/$b.elf
  hex $OUT/$b.elf $OUT/$b.hex
  echo "$b embench_lsf=$orig lsf=$lsf text=$(riscv64-unknown-elf-size $OUT/$b.elf | awk 'NR==2{print $1+$2+$3}')"
done
