# Tractography

Plugin id: `org.radspider.tractography`

TL;DR: one tool, *DTI tractography*, on a diffusion series: a diffusion tensor per voxel, deterministic streamlines
drawn as fibres in the 3D view (coloured by direction: red x, green y, blue z), and an FA map as a new series.


| Entry | Kind | Does |
|---|---|---|
| *DTI tractography* `dti_tracts` | tool, `stack = true` | Tensor fit, FA, streamlines both ways from every seed, fibres in 3D, FA series |

| Param | Default | Meaning |
|---|---|---|
| `seed_fa` | 0.3 | Seeds only where FA ≥ this |
| `stop_fa` | 0.15 | A fibre stops entering a voxel with FA below this |
| `max_angle` | 45° | A fibre stops when one step turns more than this |
| `step_mm` | 1.0 | Step length |
| `seed_stride` | 2 | One seed every n voxels along each axis |
| `min_length_mm` / `max_length_mm` | 20 / 250 | Shorter fibres are dropped; tracking stops at the maximum (half each way) |
| `segment` | 0 | 0 = seed in the whole volume; n = only inside segment n of the Segments panel (1 = top) |
| `fa_series` | on | Adds the FA map as a new series (each run adds one) |

| Item | |
|---|---|
| Model | Diffusion tensor imaging (Basser 1994): ln S = ln S0 − b gᵀDg, log-linear ordinary least squares over every volume with a b-value; FA from the eigenvalues (negatives clipped to 0) |
| Pipeline | Volumes of `ctx.stack` with a b-value; b ≥ 50 without a gradient direction (trace / ADC images) dropped → brain mask: mean b < 50 signal above 10 % of its 99th percentile → tensor fit slice by slice → main eigenvector from patient axes to the grid's axes → seeds → Euler steps both ways (nearest-voxel direction, sign kept along the path) until FA < stop, turn > max angle, the edge or the maximum length → fibres in patient mm (`rp.Fibers`) |
| Input | A multi-volume DWI series the viewer plays as 4D: at least one b < 50 volume and 6 non-collinear directions. b-values from (0018,9087) and directions from (0018,9089) only (`ctx.stack`); vendor private tags (classic Siemens / GE / Philips DWI) are not read, and such series are refused with that message |
| Limits | Single tensor: crossing fibres are not resolved. Nearest-voxel direction lookup (FACT-like), no tensor interpolation, so fibres are stepped on the voxel grid's directions. No eddy-current or motion correction, no b-matrix (gradient taken as given in patient axes). Mask is a threshold, not skull stripping. Enhanced multi-frame DWI reports one b-value and direction per instance (host limit), so it is usually refused. Fibres are not saved with the study (host) |
| Memory | The whole stack must fit radspider's volume limit (4 GB default). The plugin holds FA (4 B) and the eigenvector (12 B) per voxel plus one slice of all volumes at a time; tracking holds only the points of live fibres |
| Speed | Synthetic 48 × 40 × 24 × 31 volumes: 0.1 s. Not timed on a real brain DWI |
| Requirements | `numpy>=1.26` |
| Licence | Own code, numpy (BSD-3-Clause) |
| Verified (4.1.0) | **4.1.0: window layout only** (answer moved to `windows`). `ruff`, `tools/validate_plugins.py`. Not run: the scratch host test gave no patient geometry. GUI not checked |
| Verified | Through the SDK request path only (`radspider_plugin._handle`, radspider SDK at commit 1e42319, numpy 2.5.3, Python 3.13.18, Linux): synthetic DWI, 48 × 40 × 24 voxels of 1.8 × 2.0 × 2.5 mm on an oblique grid (rotated 20° and 10°), one b = 0 and 30 random directions at b = 1000, noise σ = 10 on S0 = 1000, two 4 mm-radius tubes (λ = 1.7, 0.3, 0.3 µm²/ms) along patient x and (0, 0.6, 0.8) in isotropic 0.8 µm²/ms. FA 0.799 in both tubes (analytic 0.80), 0.022 outside; 95 seeds, 72 fibres ≥ 20 mm, all 72 run along their tube's axis (|cos| > 0.97) and stay within it (+2.5 mm); every step 1.000 mm; points add up to the lengths. Refusal checked with no gradient directions. **Not run in radspider** (host or GUI), not on real DWI, segment seeding not run, no comparison with another tractography package |

## Evidence

TL;DR: each step of the pipeline follows a published method. The defaults for thresholds and angles are common practice; no source below sets them. Every reference below was checked in PubMed (title, journal, volume, pages, DOI). Where only the abstract was read, the row says so.

| Step in the plugin | What the source supports | Source |
|---|---|---|
| Tensor model, log-linear fit `ln S = ln S0 − b gᵀDg` | An effective diffusion tensor is estimated per voxel from a series of pulsed-gradient spin-echo measurements. Its eigenvectors give the tissue's fibre axes and its eigenvalues the diffusivities along them | Basser, Mattiello, LeBihan. *MR diffusion tensor spectroscopy and imaging.* Biophys J 1994;66:259–267. [doi:10.1016/S0006-3495(94)80775-1](https://doi.org/10.1016/S0006-3495(94)80775-1) |
| FA = √(3/2) · ‖λ − λ̄‖ / ‖λ‖ | Rotation-invariant anisotropy measures obtained by splitting D into its isotropic part (Trace(D)/3 · I) and its anisotropic part. FA is defined in this paper; only the abstract was read here, and the formula matches the standard definition | Basser, Pierpaoli. *Microstructural and physiological features of tissues elucidated by quantitative-diffusion-tensor MRI.* J Magn Reson B 1996;111:209–219. [doi:10.1006/jmrb.1996.0086](https://doi.org/10.1006/jmrb.1996.0086) |
| Main eigenvector = fibre direction; deterministic line propagation | Fibre tracking along the direction of fastest diffusion, validated against known anatomy in rat brain (FACT) | Mori, Crain, Chacko, van Zijl. *Three-dimensional tracking of axonal projections in the brain by magnetic resonance imaging.* Ann Neurol 1999;45:265–269. [doi:10.1002/1531-8249(199902)45:2<265::aid-ana21>3.0.co;2-3](https://doi.org/10.1002/1531-8249(199902)45:2%3C265::aid-ana21%3E3.0.co;2-3) |
| Seeds on a grid, then keep the tracks of interest (`seed_stride`, `segment`) | Tracks the direction of fastest diffusion from a grid of seed points, then selects the tracks that join defined regions, in living humans | Conturo et al. *Tracking neuronal fiber pathways in the living human brain.* PNAS 1999;96:10422–10427. [doi:10.1073/pnas.96.18.10422](https://doi.org/10.1073/pnas.96.18.10422) |
| Streamline integration; what the plugin does **not** do | Builds a continuous tensor field (interpolation) and integrates a Frenet equation. Reliability drops where fibre directions are nonuniform, and noise can make a trajectory hop from one tract to another. This plugin uses nearest-voxel lookup without interpolation, so these failure modes apply at least as strongly | Basser, Pajevic, Pierpaoli, Duda, Aldroubi. *In vivo fiber tractography using DT-MRI data.* Magn Reson Med 2000;44:625–632. [doi:10.1002/1522-2594(200010)44:4<625::aid-mrm17>3.0.co;2-o](https://doi.org/10.1002/1522-2594(200010)44:4%3C625::aid-mrm17%3E3.0.co;2-o) |
| Stop criteria (FA, angle), acquisition and validation caveats | Technical review of each step of DTI fibre tracking: acquisition, reconstruction algorithms, where it fails, validation. Only the abstract was read here; the default values `stop_fa` 0.15 and `max_angle` 45° are **not** taken from it | Mori, van Zijl. *Fiber tracking: principles and strategies – a technical review.* NMR Biomed 2002;15:468–480. [doi:10.1002/nbm.781](https://doi.org/10.1002/nbm.781) |
| Minimum of 6 directions (`Needs … 6 non-collinear`) | 6 directions is the mathematical minimum for 6 unknowns plus S0, not a recommendation. Monte Carlo at b = 1000 s/mm²: at least 20 unique directions for robust anisotropy, at least 30 for robust tensor orientation and mean diffusivity | Jones. *The effect of gradient sampling schemes on measures derived from diffusion tensor MRI: a Monte Carlo study.* Magn Reson Med 2004;51:807–815. [doi:10.1002/mrm.20033](https://doi.org/10.1002/mrm.20033) |
| Concepts and clinical use | Review of DTI concepts, fibre tracking and clinical applications | Le Bihan et al. *Diffusion tensor imaging: concepts and applications.* J Magn Reson Imaging 2001;13:534–546. [doi:10.1002/jmri.1076](https://doi.org/10.1002/jmri.1076) |
| Limit: single tensor, crossing fibres | About 90 % (CSD) or 63 % (ARD) of white-matter voxels hold crossing fibres; the tensor model is inadequate in most white matter, which affects tractography | Jeurissen, Leemans, Tournier, Jones, Sijbers. *Investigating the prevalence of complex fiber configurations in white matter tissue with diffusion magnetic resonance imaging.* Hum Brain Mapp 2013;34:2747–2766. [doi:10.1002/hbm.22099](https://doi.org/10.1002/hbm.22099) |
| Limit: false bundles | In a tractography challenge with ground truth (96 submissions), most methods found 90 % of the true bundles but produced many more invalid bundles than valid ones | Maier-Hein et al. *The challenge of mapping the human connectome based on diffusion tractography.* Nat Commun 2017;8:1349. [doi:10.1038/s41467-017-01285-x](https://doi.org/10.1038/s41467-017-01285-x) |
| Limit: interpretation (fibre counts, "integrity") | DTI is an approximate technique whose results are often over-interpreted; the paper ends with a list of do's and don'ts. The plugin's "Fibres kept" depends on its seeding parameters and is not a measure of anatomy | Jones, Knösche, Turner. *White matter integrity, fiber count, and other fallacies: the do's and don'ts of diffusion MRI.* NeuroImage 2013;73:239–254. [doi:10.1016/j.neuroimage.2012.06.081](https://doi.org/10.1016/j.neuroimage.2012.06.081) |
| Seeding in a segment, tract protocols | Reproducible protocols for reconstructing 11 major white-matter tracts from regions of interest. The plugin seeds from a single segment and has no inclusion or exclusion regions, so these protocols cannot be reproduced exactly | Wakana et al. *Reproducibility of quantitative tractography methods applied to cerebral white matter.* NeuroImage 2007;36:630–644. [doi:10.1016/j.neuroimage.2007.02.049](https://doi.org/10.1016/j.neuroimage.2007.02.049) |

| Not backed by a source here | |
|---|---|
| Defaults `seed_fa` 0.3, `stop_fa` 0.15, `max_angle` 45°, `step_mm` 1, length 20–250 mm | Common values in tractography software; none of the sources above was checked for them. Adjust them per study |
| Brain mask at 10 % of the 99th percentile of S0 | Own heuristic, not validated |
| FA value checked against an analytic value | Only on the synthetic phantom of the "Verified" row (0.799 against 0.80) |

## 2.0.0

| | |
|---|---|
| Verified (2.0.0) | `tools/validate_plugins.py` (manifest). Not rerun after the bump. GUI not checked |

## 3.0.0

| | |
|---|---|
| Scopes | `image.write`, `segments.read`, `view.write`. `image.read` is always held; radspider asks the user for the rest |
| Not granted | Without `view.write` no fibres, without `image.write` no FA series; a seed segment needs `segments.read` |
| Verified | Not rerun after the move to API 13 |

## 4.0.0

| | |
|---|---|
| Change | Plugin API reset to 1 (`api = 1`). No code change in what runs |
| Verified | Not rerun after the reset to plugin API 1 |
