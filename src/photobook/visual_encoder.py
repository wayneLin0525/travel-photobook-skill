"""CPU inference for the OpenAI CLIP ViT-B/32 image encoder using NumPy BLAS."""
import numpy as np
from PIL import Image

MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)


class VisualEncoder:
    def __init__(self, archive):
        with np.load(archive, allow_pickle=False) as source:
            self.weights = {}
            for name in source.files:
                if name.endswith('.scale'):
                    continue
                value = source[name]
                if value.dtype == np.int8:
                    value = (value.astype(np.float32) * source[name + '.scale']).T.copy()
                self.weights[name] = value

    def layer_norm(self, x, name):
        centered = x - x.mean(axis=-1, keepdims=True)
        inv_std = 1 / np.sqrt((centered * centered).mean(axis=-1, keepdims=True) + 1e-5)
        return centered * inv_std * self.weights[name + '.weight'] + self.weights[name + '.bias']

    def attention(self, x, name):
        qkv = x @ self.weights[name + '.in_proj_weight'] + self.weights[name + '.in_proj_bias']
        # Each of the twelve heads attends to all 50 tokens.
        q, k, v = qkv.reshape(len(x), 3, 12, 64).transpose(1, 2, 0, 3)
        logits = (q * 0.125) @ k.swapaxes(1, 2)
        scores = np.exp(logits - logits.max(axis=-1, keepdims=True))
        scores /= scores.sum(axis=-1, keepdims=True)
        result = (scores @ v).transpose(1, 0, 2).reshape(len(x), 768)
        return result @ self.weights[name + '.out_proj.weight'] + self.weights[name + '.out_proj.bias']

    def __call__(self, image):
        width, height = image.size
        short = min(width, height)
        resized = image.resize((224 * width // short, 224 * height // short), Image.Resampling.BICUBIC)
        left, top = round((resized.width - 224) / 2), round((resized.height - 224) / 2)
        crop = resized.crop((left, top, left + 224, top + 224))
        pixels = (np.asarray(crop, dtype=np.float32) / 255 - MEAN) / STD
        patches = pixels.reshape(7, 32, 7, 32, 3).transpose(0, 2, 4, 1, 3).reshape(49, -1)
        tokens = np.vstack([self.weights['class_embedding'], patches @ self.weights['conv1.weight']])
        x = self.layer_norm(tokens + self.weights['positional_embedding'], 'ln_pre')
        for layer in range(12):
            block = f'transformer.resblocks.{layer}'
            x += self.attention(self.layer_norm(x, block + '.ln_1'), block + '.attn')
            y = self.layer_norm(x, block + '.ln_2')
            y = y @ self.weights[block + '.mlp.c_fc.weight'] + self.weights[block + '.mlp.c_fc.bias']
            y *= 1 / (1 + np.exp(np.clip(-1.702 * y, -80, 80)))
            x += y @ self.weights[block + '.mlp.c_proj.weight'] + self.weights[block + '.mlp.c_proj.bias']
        vector = self.layer_norm(x[0], 'ln_post') @ self.weights['proj']
        return vector / max(np.linalg.norm(vector), 1e-8)
