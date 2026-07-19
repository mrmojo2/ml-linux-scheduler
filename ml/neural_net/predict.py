#!/usr/bin/env python3

import json
import time
import torch

print("Loading model...")

# ----------------------------
# One-time initialization
# ----------------------------

# Load encoder
with open("comm.json") as f:
    COMM_NAMES = json.load(f)

# Load normalization parameters
with open("norm.json") as f:
    norm = json.load(f)

X_min = norm["X_min"]
X_max = norm["X_max"]
y_max = norm["y_max"]

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# Load TorchScript model only once
model = torch.jit.load("timeslice.pt").to(device)
model.eval()

print(f"Model loaded on {device}.")
print("Enter task names (Ctrl+C to quit).\n")


def get_task_id(name: str):
    try:
        return COMM_NAMES.index(name)
    except ValueError:
        return -1


while True:
    try:
        task_name = input("Task name : ").strip()
        weight = float(input("Weight    : "))

        task_id = get_task_id(task_name)
        if task_id == -1:
            print("Unknown task.\n")
            continue

        # Normalize inputs
        task_range = X_max[0] - X_min[0] or 1.0
        weight_range = X_max[1] - X_min[1] or 1.0

        task_norm = (task_id - X_min[0]) / task_range
        weight_norm = (weight - X_min[1]) / weight_range

        input_tensor = torch.tensor(
            [[task_norm, weight_norm]],
            dtype=torch.float32,
            device=device,
        )

        # ----------------------------
        # Measure ONLY inference time
        # ----------------------------

        start = time.perf_counter_ns()

        with torch.no_grad():
            output = model(input_tensor)

        # Needed only if using CUDA
        if device.type == "cuda":
            torch.cuda.synchronize()

        end = time.perf_counter_ns()

        inference_ns = end - start

        pred_slice = abs(output.item()) * y_max

        print()
        print(f"comm={task_name}")
        print(f"task_id={task_id}")
        print(f"weight={weight}")
        print(f"predicted_timeslice={pred_slice:.3f}")
        print(f"inference_time={inference_ns} ns ({inference_ns/1000:.2f} us)")
        print()

    except KeyboardInterrupt:
        print("\nExiting.")
        break
