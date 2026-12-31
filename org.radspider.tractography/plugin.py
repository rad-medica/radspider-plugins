"""DTI tractography: log-linear tensor fit on ctx.stack, deterministic Euler streamlines, rp.Fibers in patient mm."""
import numpy as np

import radspider_plugin as rp


def _main(message, table, plots=(), tone="ok"):
    """The answer's window: the result as a note, then the charts and the table."""
    return [rp.Window("main", None, [rp.Note(message, tone), *plots, rp.Table(table)])]


def design(bvals, grads):
    """Rows of ln S = ln S0 - b gᵀDg in the unknowns (ln S0, Dxx, Dyy, Dzz, Dxy, Dxz, Dyz)."""
    b, g = np.asarray(bvals, float), np.asarray(grads, float)
    x, y, z = g[:, 0], g[:, 1], g[:, 2]
    return np.column_stack([np.ones_like(b), -b * x * x, -b * y * y, -b * z * z, -2 * b * x * y, -2 * b * x * z,
                            -2 * b * y * z])


def fit(stack, idx, bvals, grads, progress):
    """FA (slices, rows, columns) and the main eigenvector in patient axes (…, 3); NaN / 0 outside the brain."""
    pinv = np.linalg.pinv(design(bvals, grads))
    nz, ny, nx = stack[0].numpy().shape
    s0 = np.mean([stack[i].numpy() for i, b in zip(idx, bvals) if b < 50], axis=0)
    # shortcut: brain mask = mean low-b signal above 10 % of its 99th percentile, no skull stripping
    mask = s0 > 0.1 * np.nanpercentile(s0, 99)
    fa = np.full((nz, ny, nx), np.nan, np.float32)
    evec = np.zeros((nz, ny, nx, 3), np.float32)
    for z in range(nz):
        m = mask[z]
        if not m.any():
            continue
        sig = np.stack([stack[i].numpy()[z][m] for i in idx]).astype(np.float64)
        logs = np.log(np.maximum(sig, 1e-3 * np.maximum(sig.max(axis=0), 1e-6)))
        c = pinv @ logs
        d = np.empty((c.shape[1], 3, 3))
        d[:, 0, 0], d[:, 1, 1], d[:, 2, 2] = c[1], c[2], c[3]
        d[:, 0, 1] = d[:, 1, 0] = c[4]
        d[:, 0, 2] = d[:, 2, 0] = c[5]
        d[:, 1, 2] = d[:, 2, 1] = c[6]
        w, v = np.linalg.eigh(d)
        w = np.maximum(w, 0)
        md = w.mean(axis=1, keepdims=True)
        num = np.sqrt(((w - md) ** 2).sum(axis=1))
        den = np.sqrt((w ** 2).sum(axis=1))
        fa[z][m] = np.where(den > 0, np.sqrt(1.5) * num / np.where(den > 0, den, 1), 0)
        evec[z][m] = v[:, :, 2]
        progress(0.6 * (z + 1) / nz, "Tensor fit")
    return fa, evec


def track(fa, evec_vox, seeds, step, spacing, stop_fa, cos_max, max_steps, progress):
    """Euler streamlines both ways from each seed (voxel x, y, z). Returns the points (n, 3, voxel units) fibre by
    fibre, the point count of each seed's fibre and the seed of each point."""
    nz, ny, nx = fa.shape
    good = np.nan_to_num(fa) >= stop_fa
    dims = np.array([nx, ny, nz])
    pts, ids, keys = [seeds], [np.arange(len(seeds))], [np.zeros(len(seeds))]
    for sign in (1.0, -1.0):
        p, alive = seeds.copy(), np.arange(len(seeds))
        prev = sign * lookup(evec_vox, p)
        for k in range(1, max_steps + 1):
            # shortcut: nearest-voxel direction (FACT-like), no tensor interpolation; upgrade if fibres look jagged
            d = lookup(evec_vox, p)
            d = np.where((d * prev).sum(axis=1, keepdims=True) < 0, -d, d)
            ok = (d * prev).sum(axis=1) >= cos_max
            q = p + d * step / spacing
            r = np.rint(q).astype(int)
            ok &= np.all((r >= 0) & (r < dims), axis=1)
            r = np.clip(r, 0, dims - 1)
            ok &= good[r[:, 2], r[:, 1], r[:, 0]]
            p, prev, alive = q[ok], d[ok], alive[ok]
            if not len(alive):
                break
            pts.append(p)
            ids.append(alive)
            keys.append(np.full(len(alive), sign * k))
        progress(0.8 if sign > 0 else 0.95, "Tracking")
    ids, keys, pts = np.concatenate(ids), np.concatenate(keys), np.concatenate(pts)
    order = np.lexsort((keys, ids))
    return pts[order], np.bincount(ids, minlength=len(seeds)), ids[order]


def lookup(arr, p):
    r = np.clip(np.rint(p).astype(int), 0, np.array(arr.shape[2::-1]) - 1)
    return arr[r[:, 2], r[:, 1], r[:, 0]]


def _need(ctx, scope):
    """What is not granted is absent from the call: say so instead of "there is none"."""
    if scope not in ctx.granted:
        raise ValueError("Not granted: %s. Allow it in this plugin's permissions (Settings → Modules)" % scope)


@rp.tool("dti_tracts")
def dti_tracts(volume, ctx):
    p = ctx.params
    stack = ctx.stack
    if volume.origin is None or volume.row is None:
        raise ValueError("The series has no position in the patient: tractography needs Image Position / Orientation")
    rows_i, bvals, grads = [], [], []
    for i, v in enumerate(stack):
        if v.b_value is None:
            continue
        g = np.zeros(3) if v.gradient is None else np.asarray(v.gradient, float)
        n = np.linalg.norm(g)
        if v.b_value >= 50 and n < 0.5:
            continue  # isotropic trace / ADC image or missing direction: no tensor information
        rows_i.append(i)
        bvals.append(float(v.b_value))
        grads.append(g / n if n >= 0.5 else g)
    dirs = np.array([g for b, g in zip(bvals, grads) if b >= 50])
    if len(stack) < 7 or not any(b < 50 for b in bvals) or len(dirs) < 6 or np.linalg.matrix_rank(
            design(bvals, grads)) < 7:
        raise ValueError(
            "Needs a diffusion series with a b = 0 volume and at least 6 non-collinear gradient directions "
            "(found %d volumes, %d with a direction). b-values and directions are read from (0018,9087) and "
            "(0018,9089) only: vendor private tags are not read" % (len(stack), len(dirs)))
    fa, evec = fit(stack, rows_i, bvals, grads, ctx.progress)
    # main eigenvector from patient axes to the volume's x, y, z axes (unit, in mm)
    axes = np.array([volume.row, volume.col, volume.normal])
    evec_vox = (evec @ axes.T).astype(np.float32)
    nz, ny, nx = fa.shape
    seed_mask = np.nan_to_num(fa) >= p["seed_fa"]
    if p["segment"]:
        _need(ctx, "segments.read")
        n = p["segment"]
        if not ctx.segments or n > len(ctx.segments):
            raise ValueError("Seed segment %d asked for, but the series has %d segments on this volume: segment a "
                             "region or set the seed segment to 0" % (n, len(ctx.segments or [])))
        seed_mask &= ctx.segments[n - 1].mask()
    s = int(p["seed_stride"])
    stride = np.zeros_like(seed_mask)
    stride[::s, ::s, ::s] = True
    zz, yy, xx = np.nonzero(seed_mask & stride)
    if not len(xx):
        raise ValueError("No seed voxel: lower the seed FA threshold or the stride, or pick another segment")
    spacing = np.array(volume.spacing)
    seeds = np.column_stack([xx, yy, zz]).astype(np.float64)
    step = float(p["step_mm"])
    pts, counts, ids = track(fa, evec_vox, seeds, step, spacing, p["stop_fa"], np.cos(np.radians(p["max_angle"])),
                             int(p["max_length_mm"] / step / 2), ctx.progress)
    keep = (counts - 1) * step >= p["min_length_mm"]
    sel = keep[ids]
    pts, lengths = pts[sel], counts[keep]
    mm = pts * spacing
    patient = np.asarray(volume.origin) + mm @ axes
    ctx.progress(1.0, "Done")
    table = [["Item", "Value"], ["Volumes used", len(rows_i)], ["Gradient directions", len(dirs)],
             ["b-values (s/mm²)", ", ".join("%g" % b for b in sorted(set(bvals)))],
             ["Seeds", len(seeds)], ["Fibres kept", int(keep.sum())],
             ["Mean FA (brain mask)", round(float(np.nanmean(fa)), 3)]]
    if not keep.any():
        return rp.Result(windows=_main("No fibre reaches the minimum length: lower it or the stop FA", table, tone="warn"))
    vols = [rp.NewVolume(fa, "FA", unit="none")] if p["fa_series"] and "image.write" in ctx.granted else []
    fibres = ([rp.Fibers(patient.astype(np.float32), lengths, name="DTI", radius=0.3)]
              if "view.write" in ctx.granted else [])
    return rp.Result(windows=_main("%d fibres from %d seeds" % (int(keep.sum()), len(seeds)), table), fibers=fibres,
                     volumes=vols)
