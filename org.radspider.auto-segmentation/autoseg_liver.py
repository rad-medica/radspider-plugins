"""TotalSegmentator's liver tasks (Couinaud segments, vessels and tumour, lesions) as models of ``plugin.py``.

As TotalSegmentator runs them (``map_tasks_config.py``, ``crop: ["liver"]``): the liver of the "total" model gives a
box, the box plus ``crop_addon`` mm is cut from the series, resampled to the task's spacing and segmented by the
task's nnU-Net v2 network (``PlainConvUNet``, ``3d_fullres``, fold 0, no mirroring, step 0.5, Gaussian weights); the
labels go back into the box by nearest neighbour. The liver comes from ``autoseg_totalseg`` (task 297, 3 mm), where
upstream uses its 6 mm model (298) for the crop. Weights: the upstream zip (GitHub release, about 230 MB) is checked
against a pinned SHA-256, its checkpoint unpickled once and stored as a plain state dict read with ``weights_only=True``.
Arrays are (z, y, x) = (S, A, R), the order nnU-Net gets from a RAS file.
"""

import hashlib
import json
import os
import tempfile
import types
import urllib.error
import urllib.request
import zipfile

import numpy as np

import radspider_plugin as rp

import autoseg_cads as cads
import autoseg_totalseg as totalseg

RELEASES = "https://github.com/wasserth/TotalSegmentator/releases/download/"
# task id: (release/zip name, folder of the trainer in the zip, configuration, crop_addon in mm, SHA-256, names)
TASKS = {
    570: ("v2.5.0-weights/Dataset570_ct_liver_segments",
          "Dataset570_ct_liver_segments/nnUNetTrainerNoMirroring__nnUNetPlans__3d_fullres/", "3d_fullres", 10,
          "76f3bf368cbae7756729bf2971cb1b25a1ee8993a18495f2d563d5edfead8aac",
          ["liver_segment_%d" % i for i in range(1, 9)]),
    8: ("v2.4.0-weights/Dataset008_HepaticVessel",
        "Dataset008_HepaticVessel/nnUNetTrainer__nnUNetPlans__3d_fullres/", "3d_fullres", 20,
        "942b997c6382457ad538321f7d1eb1268d62b99a7ef3a07da674bd97856d18ef", ["liver_vessels", "liver_tumor"]),
    591: ("v2.5.0-weights/Dataset591_ct_liver_lesions_842subj",
          "Dataset591_ct_liver_lesions_842subj/nnUNetTrainer__nnUNetPlans__3d_fullres_high/", "3d_fullres_high", 10,
          "b3bdd53de65dc64a46264edfdeb491b18e8f95973a691eeccfa530d1da1678a0", ["liver_lesion"]),
}
LIVER = totalseg.NAMES.index("liver") + 1


# ---- weights: download, verify, convert ---------------------------------------------------------------------------


def cache_dir():
    d = os.environ.get("RADSPIDER_LIVER_DIR") or os.path.join(os.path.expanduser("~"), ".cache", "radspider", "liver")
    os.makedirs(d, exist_ok=True)
    return d


def task_file(task):
    """Where the converted weights of one task live in the cache (they may not be there yet)."""
    return os.path.join(cache_dir(), "task%d.pt" % task)


def fetch_zip(task, dest, progress):
    url = RELEASES + TASKS[task][0] + ".zip"
    h = hashlib.sha256()
    try:
        with urllib.request.urlopen(url, timeout=60) as r, open(dest, "wb") as f:
            total, done = int(r.headers.get("Content-Length") or 0), 0
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                h.update(chunk)
                f.write(chunk)
                done += len(chunk)
                if total:
                    progress(done / total)
    except urllib.error.URLError as e:
        raise ValueError("Could not download %s (%s)" % (url, e)) from e
    if h.hexdigest() != TASKS[task][4]:
        os.remove(dest)
        raise ValueError("The downloaded weights do not match the pinned SHA-256 (got %s); nothing was loaded"
                         % h.hexdigest())


def convert(zip_path, task, out_path, tmp):
    """Verified upstream zip -> one plain file (state dict + the numbers of plans.json). Only called on a zip whose
    SHA-256 matched."""
    import torch

    _, base, config, _, _, names = TASKS[task]
    with zipfile.ZipFile(zip_path) as z:
        plans = json.loads(z.read(base + "plans.json"))
        labels = json.loads(z.read(base + "dataset.json"))["labels"]
        ck = z.extract(base + "fold_0/checkpoint_final.pth", tmp)  # a seekable file: torch reads a zip stream slowly
    confs = plans["configurations"]
    conf = dict(confs[confs[config]["inherits_from"]]) if "inherits_from" in confs[config] else {}
    conf.update(confs[config])
    n = len(conf["conv_kernel_sizes"])
    # The network is built by this module, never imported by a name found in the file: refuse anything else.
    expected = (
        conf["UNet_class_name"] == "PlainConvUNet"
        and conf["normalization_schemes"] == ["CTNormalization"]
        and plans["transpose_forward"] == [0, 1, 2]
        and len(conf["n_conv_per_stage_encoder"]) == n == len(conf["pool_op_kernel_sizes"])
        and len(labels) == len(names) + 1
    )
    if not expected:
        raise ValueError("The plans of task %d are not the ones this plugin was written for; nothing was loaded" % task)
    # nnU-Net checkpoints hold numpy objects, so weights_only=True cannot read them. The pickle comes from the zip
    # whose hash was just verified; it is never loaded from anywhere else.
    state = torch.load(ck, map_location="cpu", weights_only=False)["network_weights"]
    os.remove(ck)
    intensity = plans["foreground_intensity_properties_per_channel"]["0"]
    base_features, top = int(conf["UNet_base_num_features"]), int(conf["unet_max_num_features"])
    model = {
        "state": dict(state),
        "patch": [int(p) for p in conf["patch_size"]],
        "spacing": [float(s) for s in conf["spacing"]],
        "classes": len(labels),
        "clip": [float(intensity["percentile_00_5"]), float(intensity["percentile_99_5"])],
        "mean": float(intensity["mean"]),
        "std": float(intensity["std"]),
        "features": [min(base_features * 2 ** i, top) for i in range(n)],
        "kernels": [[int(k) for k in ks] for ks in conf["conv_kernel_sizes"]],
        "strides": [[int(s) for s in st] for st in conf["pool_op_kernel_sizes"]],
        "encoder_convs": [int(c) for c in conf["n_conv_per_stage_encoder"]],
        "decoder_convs": [int(c) for c in conf["n_conv_per_stage_decoder"]],
    }
    part = out_path + ".part"
    torch.save(model, part)
    os.replace(part, out_path)


def ensure_task(task, progress):
    """The converted weights of one task in the cache: downloaded, verified and converted on first use."""
    path = task_file(task)
    if not os.path.exists(path):
        with tempfile.TemporaryDirectory(dir=cache_dir()) as tmp:
            message = rp.tr("Downloading the weights of liver task {task} (230 MB)", task=task)
            z = os.path.join(tmp, "weights.zip")
            fetch_zip(task, z, lambda f: progress(0.8 * f, message))
            progress(0.8, rp.tr("Converting the weights of liver task {task} (once)", task=task))
            convert(z, task, path, tmp)
    return path


def load_model(task):
    import torch
    import torch.nn as nn
    from dynamic_network_architectures.architectures.unet import PlainConvUNet

    m = torch.load(ensure_task(task, lambda f, msg: None), map_location="cpu", weights_only=True)
    net = PlainConvUNet(1, len(m["features"]), m["features"], nn.Conv3d, m["kernels"], m["strides"], m["encoder_convs"],
                        m["classes"], m["decoder_convs"], True, nn.InstanceNorm3d, {"eps": 1e-5, "affine": True}, None,
                        None, nn.LeakyReLU, {"inplace": True}, deep_supervision=False)
    net.load_state_dict(m.pop("state"))
    net.eval()
    return net, m


# ---- entry --------------------------------------------------------------------------------------------------------


def liver_box(lab, addon):
    """The box of the liver label in ``lab`` grown by ``addon`` voxels per side, one count per axis
    (TotalSegmentator ``crop_to_mask``), or None without a liver."""
    mask = lab == LIVER
    if not mask.any():
        return None
    box = []
    for axis in range(3):
        hit = np.flatnonzero(mask.any(axis=tuple(i for i in range(3) if i != axis)))
        box.append(slice(max(int(hit[0]) - addon[axis], 0), min(int(hit[-1]) + 1 + addon[axis], mask.shape[axis])))
    return tuple(box)


def segment(volume, ctx, task, step):
    """``task``: 570, 8 or 591. ``step``: window step as a fraction of the window (nnU-Net default 0.5)."""
    import torch
    from scipy.ndimage import zoom

    # The liver first (TotalSegmentator 3 mm, its own checks of units and NaN): the first third of the bar.
    sub = types.SimpleNamespace(progress=lambda f, msg="": ctx.progress(0.3 * f, msg))
    total, _ = totalseg.segment(volume, sub, 0.5)
    zyx = (volume.spacing[2], volume.spacing[1], volume.spacing[0])
    addon = [int(TASKS[task][3] / s) for s in zyx]  # mm to voxels, truncated as upstream
    box, shape = liver_box(total, addon), total.shape
    del total
    if box is None:
        raise ValueError("No liver was found in this series, so there is nothing to crop to")

    a = volume.numpy()[box]
    if np.isnan(a).any():
        a = np.where(np.isnan(a), np.nanmin(a) if not np.isnan(a).all() else 0.0, a).astype(np.float32)
    ctx.progress(0.31, rp.tr("Loading the model of liver task {task}", task=task))
    net, m = load_model(task)
    order, flip = cads.ras_axes(volume)
    ras = np.ascontiguousarray(cads.to_ras(a, order, flip), dtype=np.float32)
    spacing = [(volume.spacing[2], volume.spacing[1], volume.spacing[0])[i] for i in order]
    grid = ras.shape
    target = [max(1, round(n * s / t)) for n, s, t in zip(grid, spacing, m["spacing"])]
    # shortcut: linear resampling (nnU-Net: cubic in plane, nearest along z when anisotropic), as autoseg_totalseg.
    x = zoom(ras, [t / n for t, n in zip(target, grid)], order=1, mode="nearest", grid_mode=True)
    del a, ras
    lo, hi = m["clip"]
    x = ((np.clip(x, lo, hi) - m["mean"]) / max(m["std"], 1e-8)).astype(np.float32)

    cuda = torch.cuda.is_available()
    device = torch.device("cuda" if cuda else "cpu")
    net.to(device)

    def predict(tile):
        with torch.inference_mode(), torch.autocast("cuda", enabled=cuda):
            return net(torch.from_numpy(tile)[None, None].to(device))[0].float().cpu().numpy()

    message = rp.tr("Segmenting (liver task {task})", task=task)
    ctx.progress(0.33, message)
    lab = cads.segment_array(predict, x, m["patch"], m["classes"], step, lambda f: ctx.progress(0.33 + 0.64 * f, message))
    ctx.progress(0.98, rp.tr("Back to the series grid"))
    out = np.zeros(shape, dtype=np.uint8)
    out[box] = cads.from_ras(cads.resample_out(lab, grid), order, flip)
    return out, TASKS[task][5]

