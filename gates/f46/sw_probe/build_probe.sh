#!/bin/bash
# F46 feasibility: compile the 5 Embench programs removed upstream (sources from embench-1.0 / 1b2731f^) with G81b's
# exact compiler line and pinned support code, at LSF 1. Run in opentsense:g81b-cc from the repo root.
set -uo pipefail
S=gates/f46/sw_probe; E=gates/g81b/ext/embench-iot; SW=gates/g81b/sw; OUT=$S/out
mkdir -p $OUT; cat /compiler_version.txt > $OUT/compiler.txt
CC="riscv64-unknown-elf-gcc -march=rv32imc_zicsr -mabi=ilp32 -O2 -ffunction-sections -fdata-sections --specs=picolibc.specs -nostartfiles -T $SW/link.ld -Wl,--gc-sections"
for b in cubic minver nbody primecount st; do
  T=$S/src/$b
  if $CC -DHAVE_BOARDSUPPORT_H -DGLOBAL_SCALE_FACTOR=1 -DWARMUP_HEAT=0 -I$SW -I$E/support -I$T \
      $SW/crt0.S $SW/board.c $E/support/main.c $E/support/beebsc.c $T/*.c -lm -lc -lgcc -o $OUT/$b.elf > $OUT/$b.log 2>&1; then
    echo "$b OK size=$(riscv64-unknown-elf-size $OUT/$b.elf | awk 'NR==2{print $1+$2+$3}')"
  else
    echo "$b FAIL: $(tail -3 $OUT/$b.log | tr '\n' ' ')"
  fi
done
