import unittest

from mmgp.multi_gpu import CudaDeviceMemory, plan_contiguous_blocks


GIB = 1024 ** 3


class MultiGpuPlacementTests(unittest.TestCase):
    def setUp(self):
        self.two_t4s = (
            CudaDeviceMemory(0, "Tesla T4", 16 * GIB, 16 * GIB),
            CudaDeviceMemory(1, "Tesla T4", 16 * GIB, 16 * GIB),
        )

    def test_keeps_a_model_on_one_gpu_when_it_fits_with_reserve(self):
        plan = plan_contiguous_blocks([6 * GIB, 5 * GIB], self.two_t4s, workspace_bytes=2 * GIB)

        self.assertEqual("single", plan.mode)
        self.assertEqual((0, 0), plan.block_devices)
        self.assertEqual(0, plan.primary_device)

    def test_shards_in_order_when_one_gpu_lacks_safe_capacity(self):
        plan = plan_contiguous_blocks([8 * GIB, 8 * GIB], self.two_t4s, workspace_bytes=2 * GIB)

        self.assertEqual("sharded", plan.mode)
        self.assertEqual((0, 1), plan.block_devices)
        self.assertEqual({0, 1}, {device for device, _ in plan.device_bytes})

    def test_uses_the_fewest_gpus_that_fit(self):
        three_t4s = self.two_t4s + (CudaDeviceMemory(2, "Tesla T4", 16 * GIB, 16 * GIB),)
        plan = plan_contiguous_blocks([8 * GIB, 8 * GIB, 2 * GIB], three_t4s)

        self.assertEqual("sharded", plan.mode)
        self.assertEqual({0, 1}, {device for device, _ in plan.device_bytes})

    def test_does_not_shard_unsupported_models(self):
        plan = plan_contiguous_blocks([8 * GIB, 8 * GIB], self.two_t4s, supports_sharding=False)

        self.assertEqual("offload", plan.mode)
        self.assertEqual((), plan.block_devices)

    def test_falls_back_to_ram_offload_when_total_safe_capacity_is_too_small(self):
        limited = tuple(CudaDeviceMemory(device.index, device.name, device.total_bytes, 7 * GIB) for device in self.two_t4s)
        plan = plan_contiguous_blocks([8 * GIB, 8 * GIB], limited)

        self.assertEqual("offload", plan.mode)
        self.assertIn("capacity is insufficient", plan.reason)

    def test_partially_resides_blocks_across_gpus_when_full_placement_does_not_fit(self):
        plan = plan_contiguous_blocks([6 * GIB] * 5, self.two_t4s, workspace_bytes=2 * GIB, primary_device=0)

        self.assertEqual("partial", plan.mode)
        self.assertIn(0, plan.block_devices)
        self.assertIn(1, plan.block_devices)
        self.assertIsNone(plan.block_devices[-1])

    def test_keeps_the_requested_primary_device_even_when_another_gpu_has_more_free_memory(self):
        devices = (
            CudaDeviceMemory(0, "Tesla T4", 16 * GIB, 10 * GIB),
            CudaDeviceMemory(1, "Tesla T4", 16 * GIB, 15 * GIB),
        )
        plan = plan_contiguous_blocks([8 * GIB], devices, primary_device=0)

        self.assertEqual("offload", plan.mode)
        self.assertEqual(0, plan.primary_device)

    def test_single_gpu_falls_back_when_model_does_not_fit(self):
        plan = plan_contiguous_blocks([8 * GIB, 8 * GIB], self.two_t4s[:1])

        self.assertEqual("offload", plan.mode)
        self.assertEqual(0, plan.primary_device)

    def test_reserves_fixed_model_weights_on_primary_gpu(self):
        plan = plan_contiguous_blocks([7 * GIB, 7 * GIB], self.two_t4s, fixed_bytes=2 * GIB)

        self.assertEqual("sharded", plan.mode)
        self.assertGreaterEqual(dict(plan.device_bytes)[0], 2 * GIB)

    def test_rejects_invalid_reserve_and_sizes(self):
        with self.assertRaises(ValueError):
            plan_contiguous_blocks([1], self.two_t4s, reserve_fraction=1.0)
        with self.assertRaises(ValueError):
            plan_contiguous_blocks([-1], self.two_t4s)


if __name__ == "__main__":
    unittest.main()
