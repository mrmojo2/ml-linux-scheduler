#!/bin/bash
# Usage: ./stress_idle.sh [stress-ng args...]
# Example: ./stress_idle.sh --cpu 4 --timeout 60s
# If you don't pass --timeout, stress-ng runs until you Ctrl+C it.

set -e

BEFORE=/tmp/before.txt
AFTER=/tmp/after.txt

echo "[*] Snapshotting /proc/stat -> $BEFORE"
cat /proc/stat > "$BEFORE"

echo "[*] Starting stress-ng (Ctrl+C to stop it)..."
# Trap Ctrl+C so we still take the "after" snapshot cleanly
trap 'echo "[*] stress-ng interrupted"' INT

if [ $# -eq 0 ]; then
    # No args given: default to stressing all CPUs until interrupted
    stress-ng --cpu "$(nproc)" --cpu-load 80 || true
    #echo "not running stres-ng"
    #sleep 15
else
    stress-ng "$@" --cpu-load 80 || true
fi

echo "[*] stress-ng finished/stopped. Snapshotting /proc/stat -> $AFTER"
cat /proc/stat > "$AFTER"

echo "[*] Calculating idle%..."

read -r _ u1 n1 s1 i1 w1 irq1 si1 st1 _ < <(grep '^cpu ' "$BEFORE")
read -r _ u2 n2 s2 i2 w2 irq2 si2 st2 _ < <(grep '^cpu ' "$AFTER")

idle_before=$((i1 + w1))
idle_after=$((i2 + w2))

total_before=$((u1+n1+s1+i1+w1+irq1+si1+st1))
total_after=$((u2+n2+s2+i2+w2+irq2+si2+st2))

idle_delta=$((idle_after - idle_before))
total_delta=$((total_after - total_before))

if [ "$total_delta" -eq 0 ]; then
    echo "No time elapsed between snapshots (too fast?). Try again."
    exit 1
fi

idle_pct=$(echo "scale=2; $idle_delta / $total_delta * 100" | bc)
busy_pct=$(echo "scale=2; 100 - $idle_pct" | bc)

echo "-----------------------------------"
echo "Idle%: $idle_pct"
echo "Busy%: $busy_pct"
echo "-----------------------------------"
