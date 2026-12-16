import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace

from shared.utils.gpu_topology import report_cuda_topology


class GpuTopologyTests(unittest.TestCase):
    @staticmethod
    def fake_torch(devices):
        cuda = SimpleNamespace(
            is_available=lambda: bool(devices),
            device_count=lambda: len(devices),
            get_device_properties=lambda index: SimpleNamespace(
                name=devices[index][0],
                total_memory=devices[index][1] * 1024 ** 3,
            ),
            mem_get_info=lambda index: (
                devices[index][1] * 1024 ** 3,
                devices[index][1] * 1024 ** 3,
            ),
        )
        return SimpleNamespace(cuda=cuda)

    def test_single_gpu_warns_and_reports_ram_offload(self):
        output = io.StringIO()
        with redirect_stdout(output):
            report_cuda_topology(self.fake_torch([("Tesla T4", 16)]))

        self.assertIn("Visible CUDA GPUs: 0: Tesla T4 (16.0/16.0 GB free)", output.getvalue())
        self.assertIn("Only one CUDA GPU is available", output.getvalue())
        self.assertIn("existing RAM offload", output.getvalue())

    def test_multiple_gpus_reports_the_limited_sharding_support(self):
        output = io.StringIO()
        with redirect_stdout(output):
            report_cuda_topology(self.fake_torch([("Tesla T4", 16), ("Tesla T4", 16)]))

        self.assertIn("Visible CUDA GPUs: 0: Tesla T4 (16.0/16.0 GB free), 1: Tesla T4 (16.0/16.0 GB free)", output.getvalue())
        self.assertIn("limited to compatible MiniMax H3 variants", output.getvalue())

    def test_no_cuda_device_is_quiet(self):
        output = io.StringIO()
        with redirect_stdout(output):
            report_cuda_topology(self.fake_torch([]))

        self.assertEqual("", output.getvalue())


if __name__ == "__main__":
    unittest.main()
