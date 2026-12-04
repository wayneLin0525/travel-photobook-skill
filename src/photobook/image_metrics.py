"""The RGB luminance, four-neighbour Laplacian and 8x8 perceptual hash used by screening."""
import numpy as np
from PIL import Image


def gray_and_laplacian(image):
    rgb = np.asarray(image, dtype=np.int32)
    gray = (rgb @ [9798, 19235, 3735] + 16384) >> 15
    border = np.pad(gray, 1, mode='reflect')
    edges = border[:-2, 1:-1] + border[2:, 1:-1] + border[1:-1, :-2] + border[1:-1, 2:] - 4 * gray
    return gray, edges


def _dct_rows(values):
    # DCT-II via a mirrored real FFT. Only the first eight coefficients enter the hash.
    width = values.shape[1]
    mirrored = np.concatenate((values, values[:, ::-1]), axis=1)
    spectrum = np.fft.rfft(mirrored, axis=1)[:, :8]
    phase = np.exp(-1j * np.pi * np.arange(8) / (2 * width))
    return (spectrum * phase).real


def perceptual_hash(image):
    small = image.convert('L').resize((32, 32), Image.Resampling.LANCZOS)
    vertical = _dct_rows(np.asarray(small).T).T
    low = _dct_rows(vertical)
    return np.packbits(low > np.median(low)).tobytes().hex()
