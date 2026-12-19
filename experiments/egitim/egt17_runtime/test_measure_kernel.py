import unittest
from unittest.mock import Mock
import measure_kernel as k

class Tests(unittest.TestCase):
    def test_denies_no_cuda_before_model(self):
        torch = Mock()
        torch.cuda.is_available.return_value = False
        model = Mock()
        with self.assertRaises(ValueError): k.observe(model, torch)
        model.generate.assert_not_called()

    def test_denies_emulated_bf16_before_model(self):
        torch = Mock()
        torch.cuda.is_available.return_value = True
        torch.cuda.device_count.return_value = 1
        torch.cuda.is_bf16_supported.return_value = False
        model = Mock()
        with self.assertRaises(ValueError): k.observe(model, torch)
        model.generate.assert_not_called()

    def test_denies_unfrozen_before_model(self):
        torch = Mock()
        torch.cuda.is_available.return_value = True
        torch.cuda.device_count.return_value = 1
        torch.cuda.is_bf16_supported.return_value = True
        model = Mock()
        model.parameters.return_value = [Mock(requires_grad=True)]
        with self.assertRaises(ValueError): k.observe(model, torch)
        model.generate.assert_not_called()

if __name__ == "__main__": unittest.main()
