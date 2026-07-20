#!/usr/bin/env python3
"""
Standalone torchviz visualizer for TimeSliceNet.

Loads weights from your existing timeslice.pt (TorchScript export) into a
fresh TimeSliceNet instance, runs a dummy forward pass, and renders the
autograd graph as a PNG using torchviz + graphviz.

Usage:
    python3 visualize_timeslice_net.py [path/to/timeslice.pt]

If no path is given, it defaults to "timeslice.pt" in the current directory.
Output: timeslice_net_graph.png (+ .gv source file)
"""

import sys
import torch
import torch.nn as nn
from torchviz import make_dot


class TimeSliceNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(2, 32),
            nn.ReLU(),
            nn.Linear(32, 32),
            nn.ReLU(),
            nn.Linear(32, 32),
            nn.ReLU(),
            nn.Linear(32, 1)
        )

    def forward(self, x):
        return self.net(x)


def load_weights_from_traced(model: nn.Module, traced_path: str, device: torch.device):
    """Pull the state_dict out of a TorchScript-traced model and load it
    into a plain nn.Module so torchviz can build an autograd graph."""
    traced = torch.jit.load(traced_path, map_location=device)
    traced_state = traced.state_dict()

    # TorchScript tracing of nn.Sequential keeps matching param names
    # (e.g. "net.0.weight", "net.0.bias", ...), so this should load cleanly.
    missing, unexpected = model.load_state_dict(traced_state, strict=False)
    if missing or unexpected:
        print(f"[warn] missing keys: {missing}")
        print(f"[warn] unexpected keys: {unexpected}")
        print("[warn] falling back to randomly-initialized weights for any unmatched layers")
    return model


def main():
    traced_path = sys.argv[1] if len(sys.argv) > 1 else "timeslice.pt"
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    model = TimeSliceNet().to(device)

    try:
        load_weights_from_traced(model, traced_path, device)
        print(f"Loaded weights from {traced_path}")
    except FileNotFoundError:
        print(f"[warn] {traced_path} not found — visualizing with random init weights instead")

    model.eval()

    # Dummy input: batch=1, features=2 (task_id_norm, weight_norm)
    x = torch.randn(1, 2, requires_grad=True).to(device)
    y = model(x)

    dot = make_dot(y, params=dict(model.named_parameters()),show_attrs=True, show_saved=True)
    dot.format = "png"
    out_path = dot.render("timeslice_net_graph")

    print(f"Graph written to: {out_path}")


if __name__ == "__main__":
    main()
