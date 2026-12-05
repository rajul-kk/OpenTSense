#!/bin/bash
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
exec python -u gates/f46/dry/probe.py gates/f46/dry/probe-v2-check.json
