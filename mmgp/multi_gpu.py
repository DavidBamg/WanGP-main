"""Memory-aware placement plans for contiguous transformer block towers."""

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class CudaDeviceMemory:
    index: int
    name: str
    total_bytes: int
    free_bytes: int


@dataclass(frozen=True)
class ModelPlacement:
    mode: str
    primary_device: int
    block_devices: tuple[int | None, ...]
    device_bytes: tuple[tuple[int, int], ...]
    reason: str


def visible_cuda_devices(torch_module):
    """Return visible CUDA devices with driver-reported free and total memory."""
    cuda = torch_module.cuda
    if not cuda.is_available():
        return ()

    devices = []
    for index in range(cuda.device_count()):
        properties = cuda.get_device_properties(index)
        free_bytes, total_bytes = cuda.mem_get_info(index)
        devices.append(CudaDeviceMemory(index, properties.name, int(total_bytes), int(free_bytes)))
    return tuple(devices)


def plan_contiguous_blocks(
    block_sizes: Sequence[int],
    devices: Sequence[CudaDeviceMemory],
    *,
    workspace_bytes: int = 0,
    fixed_bytes: int = 0,
    reserve_fraction: float = 0.15,
    supports_sharding: bool = True,
    primary_device: int | None = None,
) -> ModelPlacement:
    """Choose one device or contiguous block shards, keeping a VRAM reserve on each card.

    A ``partial`` plan keeps a contiguous prefix resident across GPUs and leaves
    the remaining blocks to MMGP's existing RAM/VRAM offloader.
    """
    if not 0 <= reserve_fraction < 1:
        raise ValueError("reserve_fraction must be between 0 and 1")
    if workspace_bytes < 0 or fixed_bytes < 0:
        raise ValueError("workspace_bytes and fixed_bytes must be non-negative")
    if any(size < 0 for size in block_sizes):
        raise ValueError("block sizes must be non-negative")
    if not devices:
        return ModelPlacement("offload", -1, (), (), "no visible CUDA devices")

    if primary_device is None:
        primary = max(devices, key=lambda device: (device.free_bytes, device.total_bytes))
    else:
        primary = next((device for device in devices if device.index == primary_device), None)
        if primary is None:
            raise ValueError("primary_device must identify a visible CUDA device")
    ordered = [primary] + sorted(
        (device for device in devices if device.index != primary.index),
        key=lambda device: (device.free_bytes, device.total_bytes),
        reverse=True,
    )
    weights_bytes = sum(block_sizes) + fixed_bytes

    def usable(device):
        reserve = max(int(device.total_bytes * reserve_fraction), workspace_bytes)
        return max(0, min(device.free_bytes, device.total_bytes) - reserve)

    if weights_bytes <= usable(primary):
        return ModelPlacement("single", primary.index, tuple(primary.index for _ in block_sizes),
                              ((primary.index, weights_bytes),), "model and workspace fit on one GPU with reserve")

    if usable(primary) <= fixed_bytes:
        return ModelPlacement("offload", primary.index, (), (), "fixed model weights do not fit on the primary GPU with reserve")
    ordered = [primary] + [device for device in ordered[1:] if usable(device) > 0]
    if len(ordered) < 2:
        return ModelPlacement("offload", primary.index, (), (), "one GPU cannot fit the model with the requested reserve")
    if not supports_sharding:
        return ModelPlacement("offload", primary.index, (), (), "model architecture does not support safe block sharding")
    if not block_sizes:
        return ModelPlacement("offload", primary.index, (), (), "model has no shardable blocks")

    prefix = [0]
    for size in block_sizes:
        prefix.append(prefix[-1] + size)

    def partition(device_count, block_count, primary_capacity=None):
        selected = ordered[:device_count]
        capacities = [
            max(
                0,
                (primary_capacity if device.index == primary.index and primary_capacity is not None else usable(device))
                - (fixed_bytes if device.index == primary.index else 0),
            )
            for device in selected
        ]
        best = [[float("inf")] * (block_count + 1) for _ in range(device_count + 1)]
        cuts = [[None] * (block_count + 1) for _ in range(device_count + 1)]
        best[0][0] = 0.0
        for device_no in range(1, device_count + 1):
            capacity = capacities[device_no - 1]
            for end in range(device_no, block_count + 1):
                for start in range(device_no - 1, end):
                    previous = best[device_no - 1][start]
                    segment_bytes = prefix[end] - prefix[start]
                    if previous == float("inf") or segment_bytes > capacity:
                        continue
                    load = segment_bytes / capacity if capacity else float("inf")
                    score = max(previous, load)
                    if score < best[device_no][end]:
                        best[device_no][end] = score
                        cuts[device_no][end] = start

        if best[device_count][block_count] == float("inf"):
            return None

        assignments = [None] * block_count
        per_device = []
        end = block_count
        for device_no in range(device_count, 0, -1):
            start = cuts[device_no][end]
            device = selected[device_no - 1]
            for block_index in range(start, end):
                assignments[block_index] = device.index
            per_device.append(
                (device.index, prefix[end] - prefix[start] + (fixed_bytes if device.index == primary.index else 0))
            )
            end = start
        return tuple(assignments), tuple(reversed(per_device))

    selected_plan = None
    for device_count in range(2, min(len(ordered), len(block_sizes)) + 1):
        selected_plan = partition(device_count, len(block_sizes))
        if selected_plan is not None:
            break
    if selected_plan is None:
        # If the whole model cannot be resident, use multiple GPUs for a
        # contiguous prefix while preserving room for a streamed block.
        primary_capacity = max(0, usable(primary) - max(block_sizes, default=0))
        partial_plan = None
        partial_end = 0
        partial_device_count = 0
        prefix = [0]
        for size in block_sizes:
            prefix.append(prefix[-1] + size)
        for device_count in range(2, min(len(ordered), len(block_sizes)) + 1):
            selected = ordered[:device_count]
            capacities = [
                max(
                    0,
                    (primary_capacity if device.index == primary.index else usable(device))
                    - (fixed_bytes if device.index == primary.index else 0),
                )
                for device in selected
            ]
            feasible = [[False] * (len(block_sizes) + 1) for _ in range(device_count + 1)]
            cuts = [[None] * (len(block_sizes) + 1) for _ in range(device_count + 1)]
            feasible[0][0] = True
            for device_no in range(1, device_count + 1):
                capacity = capacities[device_no - 1]
                for end in range(device_no, len(block_sizes) + 1):
                    for start in range(device_no - 1, end):
                        if feasible[device_no - 1][start] and prefix[end] - prefix[start] <= capacity:
                            feasible[device_no][end] = True
                            cuts[device_no][end] = start
                            break
            ends = [end for end in range(device_count, len(block_sizes) + 1) if feasible[device_count][end]]
            if not ends:
                continue
            end = max(ends)
            if end > partial_end or (end == partial_end and (partial_device_count == 0 or device_count < partial_device_count)):
                assignments = [None] * len(block_sizes)
                per_device = []
                cursor = end
                for device_no in range(device_count, 0, -1):
                    start = cuts[device_no][cursor]
                    device = selected[device_no - 1]
                    for block_index in range(start, cursor):
                        assignments[block_index] = device.index
                    per_device.append(
                        (device.index, prefix[cursor] - prefix[start] + (fixed_bytes if device.index == primary.index else 0))
                    )
                    cursor = start
                partial_plan = (tuple(assignments), tuple(reversed(per_device)))
                partial_end = end
                partial_device_count = device_count
        if partial_plan is None:
            return ModelPlacement("offload", primary.index, (), (), "combined safe GPU capacity is insufficient")
        assignments, per_device = partial_plan
        return ModelPlacement(
            "partial",
            primary.index,
            assignments,
            per_device,
            f"{partial_end} of {len(block_sizes)} blocks fit across GPUs; remaining blocks use MMGP offload",
        )

    assignments, per_device = selected_plan
    return ModelPlacement(
        "sharded",
        primary.index,
        assignments,
        per_device,
        "single-GPU safe capacity exceeded; contiguous shards fit across GPUs with reserve",
    )
