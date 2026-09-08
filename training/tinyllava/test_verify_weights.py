import tempfile
import unittest
from pathlib import Path
import torch
from safetensors.torch import save_file
from verify_weights import verify_weights

class WeightVerification(unittest.TestCase):
    def test_renamed_tensor_and_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'native'; target=Path(folder)/'serving'
            source.mkdir(); target.mkdir()
            value=torch.arange(6,dtype=torch.float32).reshape(2,3)
            save_file({'connector._connector.0.weight':value},source/'model.safetensors')
            save_file({'multi_modal_projector.linear_1.weight':value},target/'model.safetensors')
            self.assertTrue(verify_weights(source,target)['all_tensors_exact'])
            save_file({'multi_modal_projector.linear_1.weight':value+1},target/'model.safetensors')
            with self.assertRaises(ValueError): verify_weights(source,target)
            save_file({'wrong.weight':value},target/'model.safetensors')
            with self.assertRaises(ValueError): verify_weights(source,target)

if __name__=='__main__': unittest.main()
