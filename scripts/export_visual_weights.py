"""Build-only conversion of the verified OpenAI CLIP checkpoint to visual weights."""
import argparse
import hashlib
from pathlib import Path

import numpy as np
import torch

CHECKPOINT_SHA256 = '40d365715913c9da98579312b702a82c18be219cc2a73407c4526f58eba950af'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('checkpoint', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    with args.checkpoint.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != CHECKPOINT_SHA256:
            parser.error('Unexpected OpenAI checkpoint')
    weights = torch.jit.load(str(args.checkpoint), map_location='cpu').visual.state_dict()
    arrays = {}
    for name, tensor in weights.items():
        data = tensor.float().numpy()
        if name == 'conv1.weight':
            data = data.reshape(data.shape[0], -1)
        if name == 'proj':
            data = data.T
        if data.ndim == 2 and name != 'positional_embedding':
            scale = np.maximum(np.abs(data).max(axis=1, keepdims=True) / 127, 1e-12)
            arrays[name + '.scale'] = scale
            arrays[name] = np.rint(data / scale).astype(np.int8)
        else:
            arrays[name] = data
    np.savez_compressed(args.output, **arrays)


if __name__ == '__main__':
    main()
