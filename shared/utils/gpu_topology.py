from mmgp.multi_gpu import visible_cuda_devices


def report_cuda_topology(torch_module):
    """Report the CUDA devices WanGP can see and the current multi-GPU support."""
    devices = visible_cuda_devices(torch_module)
    if not devices:
        return

    count = len(devices)
    description = ", ".join(
        f"{device.index}: {device.name} ({device.free_bytes / (1024 ** 3):.1f}/"
        f"{device.total_bytes / (1024 ** 3):.1f} GB free)"
        for device in devices
    )

    print(f"Visible CUDA GPUs: {description}")
    if count == 1:
        print(
            "WARNING: Only one CUDA GPU is available. WanGP will use it; models "
            "that do not fit retain MMGP's existing RAM offload. Multi-GPU "
            "sharding is unavailable."
        )
    elif count > 1:
        print(
            "Multiple CUDA GPUs are visible. Automatic block sharding is "
            "currently limited to compatible MiniMax H3 variants; other "
            "models retain their existing placement and offload behavior."
        )
