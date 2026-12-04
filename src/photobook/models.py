from __future__ import annotations
from pathlib import Path
import numpy as np
from .core import file_hash, fingerprint, write, require, environment
from .images import open_photo
from .assets import model_asset

MODEL = 'ViT-B-32-quickgelu'
PRETRAINED = 'openai'


def load_model(cache=None):
    from .visual_encoder import VisualEncoder
    weights, spec = model_asset(cache)
    model = VisualEncoder(weights)
    provenance = dict(model=spec['architecture'], model_id=spec['id'], pretrained=spec['pretrained'],
                      backend='numpy-cpu-int8-weights', source=spec['url'], license=spec['license'],
                      weights=[dict(filename=weights.name, sha256=spec['sha256'])],
                      preprocess='RGB / shortest edge 224 bicubic / center crop / OpenAI CLIP mean and std',
                      environment=environment())
    write(weights.parent / 'model-provenance.json', provenance)
    return model, provenance


def encode_paths(paths, cache=None):
    model, provenance = load_model(cache)
    return np.stack([model(open_photo(path)) for path in paths]), provenance


def embed(run, model_cache=None, *, limit=None):
    """Bound work per advance; vectors survive interruptions before stage commit."""
    run.verify_sources()
    ids = run.snapshot('screen')['data']['active']
    require(ids, '没有可分析照片')
    model, provenance = load_model(model_cache)
    key = fingerprint(dict(model=provenance['model_id'], weights=provenance['weights'],
                           preprocess=provenance['preprocess'], environment=provenance['environment']))
    photos = run.photos(); vectors = []; computed = 0
    for i, pid in enumerate(ids):
        p = photos[pid]; path = run.root / 'cache/vectors' / key / (p['sha256'] + '.npy')
        if path.exists():
            v = np.load(path, allow_pickle=False)
        else:
            if limit is not None and computed >= limit:
                return dict(pending=True, completed=i, total=len(ids))
            require(file_hash(run.source / p['path']) == p['sha256'], '编码前源文件已变化：' + pid)
            v = model(open_photo(run.source / p['path']))
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix('.tmp')
            with tmp.open('wb') as f:
                np.save(f, v)
            tmp.replace(path); computed += 1
        require(np.isfinite(v).all() and abs(np.linalg.norm(v)-1) < 1e-3, f'无效向量：{pid}')
        vectors.append(v)
        if limit is None and i % 25 == 0:
            print(f'向量分析 {i+1}/{len(ids)}', flush=True)
    matrix = np.stack(vectors)
    target = run.root / 'cache' / ('matrix-' + fingerprint([ids, key]) + '.npz')
    np.savez_compressed(target, ids=np.array(ids), vectors=matrix)
    run.verify_sources()
    return run.commit('embed', dict(ids=ids, matrix=str(target.relative_to(run.root)), model=provenance))
