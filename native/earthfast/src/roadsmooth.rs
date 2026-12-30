use numpy::{IntoPyArray, PyArray1, PyReadonlyArray1, PyReadonlyArray2};
use pyo3::prelude::*;

/// Solve a small 3x3 symmetric positive semi-definite normal system via Gaussian elimination with partial pivoting.
fn solve_3x3(mut a: [[f64; 3]; 3], mut b: [f64; 3]) -> Option<[f64; 3]> {
    for col in 0..3 {
        let mut piv = col;
        let mut best = a[col][col].abs();
        for row in (col + 1)..3 {
            if a[row][col].abs() > best {
                best = a[row][col].abs();
                piv = row;
            }
        }
        if best < 1e-18 {
            return None;
        }
        if piv != col {
            a.swap(col, piv);
            b.swap(col, piv);
        }
        let inv = 1.0 / a[col][col];
        for row in (col + 1)..3 {
            let f = a[row][col] * inv;
            if f == 0.0 {
                continue;
            }
            for k in col..3 {
                a[row][k] -= f * a[col][k];
            }
            b[row] -= f * b[col];
        }
    }
    let mut x = [0.0; 3];
    for i in (0..3).rev() {
        let mut s = b[i];
        for j in (i + 1)..3 {
            s -= a[i][j] * x[j];
        }
        x[i] = s / a[i][i];
    }
    Some(x)
}

/// Stage 1: Tricube-weighted cubic Savitzky-Golay filter with in-bounds local quadratic LOESS at boundaries.
/// Suppresses 30 m DEM staircase steps while reproducing linear grades and quadratic crests/sags without ghost overshoot.
fn stage1_tricube_sg3(z: &[f64], step: f64, half_m: f64) -> Vec<f64> {
    let n = z.len();
    if n < 4 || half_m <= step {
        return z.to_vec();
    }
    let h = ((half_m / step).round() as usize).clamp(3, n - 1);

    let rad = h as f64 + 0.5;
    let mut w = Vec::with_capacity(2 * h + 1);
    let mut t2 = Vec::with_capacity(2 * h + 1);
    let (mut s0, mut s2, mut s4) = (0.0f64, 0.0f64, 0.0f64);
    for d in -(h as isize)..=(h as isize) {
        let t = d as f64 / rad;
        let u = t.abs();
        let wt = (1.0 - u * u * u).max(0.0).powi(3);
        let tt = t * t;
        s0 += wt;
        s2 += wt * tt;
        s4 += wt * tt * tt;
        w.push(wt);
        t2.push(tt);
    }
    let det = s0 * s4 - s2 * s2;
    if det.abs() < 1e-18 {
        return z.to_vec();
    }
    let a0 = s4 / det;
    let a2 = -s2 / det;
    let ker: Vec<f64> = w.iter().zip(&t2).map(|(&wt, &tt)| wt * (a0 + a2 * tt)).collect();

    let loess_at = |i: usize| -> f64 {
        let (lo, hi) = if i < h {
            (0usize, (2 * h).min(n - 1))
        } else {
            (n.saturating_sub(2 * h + 1), n - 1)
        };
        let b_rad = ((i - lo).max(hi - i) as f64).max(1.0) + 0.5;
        let mut ata = [[0.0f64; 3]; 3];
        let mut atb = [0.0f64; 3];
        for (j, &zv) in z.iter().enumerate().take(hi + 1).skip(lo) {
            let t = (j as f64 - i as f64) / b_rad;
            let u = t.abs();
            let wt = (1.0 - u * u * u).max(0.0).powi(3);
            let p = [1.0, t, t * t];
            for r in 0..3 {
                atb[r] += wt * p[r] * zv;
                for c in 0..3 {
                    ata[r][c] += wt * p[r] * p[c];
                }
            }
        }
        for (r, row) in ata.iter_mut().enumerate() {
            row[r] += 1e-12;
        }
        solve_3x3(ata, atb).map_or(z[i], |c| c[0])
    };

    (0..n)
        .map(|i| {
            if i >= h && i + h < n {
                let base = i - h;
                ker.iter().zip(&z[base..=(i + h)]).map(|(&k, &zv)| k * zv).sum()
            } else {
                loess_at(i)
            }
        })
        .collect()
}

/// Solve (I + lam * D3^T D3) z = target with z[pin] == pin_val exactly, in O(n) via banded Cholesky.
/// D3 annihilates all quadratic polynomials (crests and sags) while strongly attenuating high-frequency ripples.
fn solve_d3_pinned(target: &[f64], pin_val: &[f64], pin: &[bool], lam: f64) -> Vec<f64> {
    let n = target.len();
    if n < 4 || !(lam > 0.0) {
        return (0..n)
            .map(|i| if pin[i] { pin_val[i] } else { target[i] })
            .collect();
    }
    let mut free_of = vec![None; n];
    let mut orig_of = Vec::with_capacity(n);
    for (i, &is_pin) in pin.iter().enumerate() {
        if !is_pin {
            free_of[i] = Some(orig_of.len());
            orig_of.push(i);
        }
    }
    let m = orig_of.len();
    if m == 0 {
        return pin_val.to_vec();
    }

    // Upper band storage: ab[p * 4 + d] = A[p, p + d] for d = 0..4.
    let mut ab = vec![0.0f64; m * 4];
    let mut rhs: Vec<f64> = orig_of.iter().map(|&i| target[i]).collect();
    for p in 0..m {
        ab[p * 4] = 1.0;
    }

    const C: [f64; 4] = [-1.0, 3.0, -3.0, 1.0];
    for r in 0..(n - 3) {
        for a in 0..4 {
            if let Some(pa) = free_of[r + a] {
                for b in 0..4 {
                    let w = lam * C[a] * C[b];
                    if let Some(pb) = free_of[r + b] {
                        if pb >= pa {
                            ab[pa * 4 + (pb - pa)] += w;
                        }
                    } else {
                        rhs[pa] -= w * pin_val[r + b];
                    }
                }
            }
        }
    }

    // Banded Cholesky: L[i, i - d] stored at l[i * 4 + d] for d = 0..4.
    let mut l = vec![0.0f64; m * 4];
    let l_at = |l: &[f64], i: usize, j: usize| -> f64 { l[i * 4 + (i - j)] };
    for i in 0..m {
        let j0 = i.saturating_sub(3);
        for j in j0..=i {
            let mut sum = ab[j * 4 + (i - j)]; // A[i, j] == A[j, i]
            for k in j0..j {
                sum -= l_at(&l, i, k) * l_at(&l, j, k);
            }
            if i == j {
                l[i * 4] = sum.max(1e-18).sqrt();
            } else {
                l[i * 4 + (i - j)] = sum / l[j * 4];
            }
        }
    }

    // Forward solve L y = rhs
    let mut y = vec![0.0f64; m];
    for i in 0..m {
        let mut sum = rhs[i];
        for j in i.saturating_sub(3)..i {
            sum -= l_at(&l, i, j) * y[j];
        }
        y[i] = sum / l[i * 4];
    }

    // Backward solve L^T x = y
    let mut x = vec![0.0f64; m];
    for i in (0..m).rev() {
        let mut sum = y[i];
        for j in (i + 1)..(i + 4).min(m) {
            sum -= l_at(&l, j, i) * x[j];
        }
        x[i] = sum / l[i * 4];
    }

    let mut out = pin_val.to_vec();
    for (p, &i) in orig_of.iter().enumerate() {
        out[i] = x[p];
    }
    out
}

/// Enforce |dz/ds| <= max_grade on unpinned vertices via symmetric slope relaxation.
fn clamp_grade(z: &mut [f64], pin: &[bool], step: f64, max_grade: f64) {
    let n = z.len();
    if n < 2 || !(max_grade > 0.0) {
        return;
    }
    let lim = max_grade * step;
    for _ in 0..120 {
        let mut changed = false;
        for i in 0..(n - 1) {
            let diff = z[i + 1] - z[i];
            if diff.abs() > lim + 1e-12 {
                let excess = diff - diff.clamp(-lim, lim);
                match (pin[i], pin[i + 1]) {
                    (false, false) => {
                        z[i] += 0.5 * excess;
                        z[i + 1] -= 0.5 * excess;
                        changed = true;
                    }
                    (true, false) => {
                        z[i + 1] -= excess;
                        changed = true;
                    }
                    (false, true) => {
                        z[i] += excess;
                        changed = true;
                    }
                    (true, true) => {}
                }
            }
        }
        for i in (0..(n - 1)).rev() {
            let diff = z[i + 1] - z[i];
            if diff.abs() > lim + 1e-12 {
                let excess = diff - diff.clamp(-lim, lim);
                match (pin[i], pin[i + 1]) {
                    (false, false) => {
                        z[i] += 0.5 * excess;
                        z[i + 1] -= 0.5 * excess;
                        changed = true;
                    }
                    (true, false) => {
                        z[i + 1] -= excess;
                        changed = true;
                    }
                    (false, true) => {
                        z[i] += excess;
                        changed = true;
                    }
                    (true, true) => {}
                }
            }
        }
        if !changed {
            break;
        }
    }
}

/// Core spline-like two-stage longitudinal profile smoother (pure Rust, also unit-tested in cargo test).
#[allow(clippy::too_many_arguments)]
pub fn smooth_profile_spline_core(
    z: &[f64],
    step: f64,
    strength: f64,
    max_vcurv: f64,
    max_grade: f64,
    anchor_start: bool,
    anchor_end: bool,
    anchor_mask: Option<&[bool]>,
) -> Vec<f64> {
    let n = z.len();
    if n == 0 {
        return Vec::new();
    }
    let mut pin = vec![false; n];
    if let Some(mask) = anchor_mask {
        for (p, &m) in pin.iter_mut().zip(mask.iter()) {
            *p = m;
        }
    }
    if anchor_start {
        pin[0] = true;
    }
    if anchor_end {
        pin[n - 1] = true;
    }

    let s = strength.clamp(0.0, 1.0);
    if n < 3 || s <= 0.0 || !(step > 0.0 && step.is_finite()) || !z.iter().all(|v| v.is_finite()) {
        return z.to_vec();
    }

    // Stage 1: Curvature/grade-preserving Cubic Savitzky-Golay filter.
    let half_m = 24.0 + 24.0 * s;
    let z1 = stage1_tricube_sg3(z, step, half_m);

    // Stage 2: Third-derivative (jerk) smoothing via step-invariant banded Cholesky with exact anchor
    // preservation, followed by vertical curvature (|d2z/ds2| <= max_vcurv) and grade projection.
    let ell = 5.0 + 12.0 * s;
    let mu = (ell / step).powi(6).min(1.0e7);
    let mut z2 = solve_d3_pinned(&z1, z, &pin, mu);

    clamp_grade(&mut z2, &pin, step, max_grade);

    if max_vcurv > 0.0 && n >= 3 {
        let ds2 = step * step;
        for _ in 0..300 {
            let mut max_excess = 0.0f64;
            for i in 1..(n - 1) {
                if pin[i] {
                    continue;
                }
                let d2 = (z2[i - 1] - 2.0 * z2[i] + z2[i + 1]) / ds2;
                let excess = d2.abs() - max_vcurv;
                if excess > 0.0 {
                    max_excess = max_excess.max(excess);
                    let target_d2 = d2.clamp(-max_vcurv, max_vcurv);
                    let zn = 0.5 * (z2[i - 1] + z2[i + 1] - target_d2 * ds2);
                    z2[i] += 0.9 * (zn - z2[i]);
                }
            }
            if max_excess <= max_vcurv * 1e-4 {
                break;
            }
        }
        clamp_grade(&mut z2, &pin, step, max_grade);
    }

    for (i, &is_pin) in pin.iter().enumerate() {
        if is_pin {
            z2[i] = z[i];
        }
    }
    z2
}

/// Fritsch-Carlson monotone piecewise cubic Hermite tangents (dz/ds per vertex).
pub fn hermite_tangents_core(xy: &[[f64; 2]], z: &[f64]) -> Vec<f64> {
    let n = xy.len();
    if n == 0 {
        return Vec::new();
    }
    if n == 1 {
        return vec![0.0];
    }
    let mut ds = Vec::with_capacity(n - 1);
    let mut delta = Vec::with_capacity(n - 1);
    for i in 0..(n - 1) {
        let len = (xy[i + 1][0] - xy[i][0]).hypot(xy[i + 1][1] - xy[i][1]);
        ds.push(len);
        delta.push(if len > 1e-9 { (z[i + 1] - z[i]) / len } else { 0.0 });
    }
    if n == 2 {
        return vec![delta[0], delta[0]];
    }

    let mut g = vec![0.0f64; n];
    for k in 1..(n - 1) {
        let (d0, d1) = (delta[k - 1], delta[k]);
        if d0 * d1 <= 0.0 || !d0.is_finite() || !d1.is_finite() {
            g[k] = 0.0;
        } else {
            let (h0, h1) = (ds[k - 1], ds[k]);
            let w1 = 2.0 * h1 + h0;
            let w2 = h1 + 2.0 * h0;
            g[k] = (w1 + w2) / (w1 / d0 + w2 / d1);
        }
    }

    let end_slope = |h0: f64, h1: f64, d0: f64, d1: f64| -> f64 {
        if h0 <= 1e-9 || !d0.is_finite() {
            return 0.0;
        }
        if h1 <= 1e-9 || !d1.is_finite() {
            return d0;
        }
        let mut s = ((2.0 * h0 + h1) * d0 - h0 * d1) / (h0 + h1);
        if s * d0 <= 0.0 {
            s = 0.0;
        } else if d0 * d1 <= 0.0 && s.abs() > 3.0 * d0.abs() {
            s = 3.0 * d0;
        }
        s
    };

    g[0] = end_slope(ds[0], ds[1], delta[0], delta[1]);
    g[n - 1] = end_slope(ds[n - 2], ds[n - 3], delta[n - 2], delta[n - 3]);
    g
}

/// Two-stage longitudinal road profile smoother (cubic Savitzky-Golay + banded D3/curvature projection).
#[pyfunction]
#[pyo3(signature = (z, step, strength, max_vcurv=0.012, max_grade=0.35, anchor_start=true, anchor_end=true, anchor_mask=None))]
#[allow(clippy::too_many_arguments)]
pub fn smooth_profile_spline<'py>(
    py: Python<'py>,
    z: PyReadonlyArray1<'py, f64>,
    step: f64,
    strength: f64,
    max_vcurv: f64,
    max_grade: f64,
    anchor_start: bool,
    anchor_end: bool,
    anchor_mask: Option<PyReadonlyArray1<'py, bool>>,
) -> PyResult<Bound<'py, PyArray1<f64>>> {
    let zv = z.as_array();
    let z_vec: Vec<f64> = zv.iter().copied().collect();
    let mask_vec: Option<Vec<bool>> = match anchor_mask {
        Some(m) => {
            let ma = m.as_array();
            if ma.len() != z_vec.len() {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "smooth_profile_spline: anchor_mask length must match z",
                ));
            }
            Some(ma.iter().copied().collect())
        }
        None => None,
    };
    let out = py.allow_threads(|| {
        smooth_profile_spline_core(
            &z_vec,
            step,
            strength,
            max_vcurv,
            max_grade,
            anchor_start,
            anchor_end,
            mask_vec.as_deref(),
        )
    });
    Ok(out.into_pyarray(py))
}

/// Fritsch-Carlson monotone piecewise cubic Hermite slopes (dz/ds) per vertex of polyline xy (n, >=2) and heights z (n,).
#[pyfunction]
pub fn hermite_tangents<'py>(
    py: Python<'py>,
    xy: PyReadonlyArray2<'py, f64>,
    z: PyReadonlyArray1<'py, f64>,
) -> PyResult<Bound<'py, PyArray1<f64>>> {
    let p = xy.as_array();
    let zv = z.as_array();
    let n = p.nrows();
    if p.ncols() < 2 || zv.len() != n {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "hermite_tangents: xy (n, >=2) and z (n,) must match",
        ));
    }
    let pts: Vec<[f64; 2]> = (0..n).map(|i| [p[[i, 0]], p[[i, 1]]]).collect();
    let z_vec: Vec<f64> = zv.iter().copied().collect();
    let out = py.allow_threads(|| hermite_tangents_core(&pts, &z_vec));
    Ok(out.into_pyarray(py))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn preserves_parabolic_crest_and_suppresses_staircase() {
        let step = 2.0;
        let n = 201;
        let s: Vec<f64> = (0..n).map(|i| i as f64 * step).collect();
        let crest: Vec<f64> = s.iter().map(|&x| 100.0 - 0.0006 * (x - 200.0).powi(2)).collect();
        let sm_crest = smooth_profile_spline_core(&crest, step, 1.0, 0.012, 0.35, false, false, None);
        for (a, b) in sm_crest.iter().zip(&crest) {
            assert!((a - b).abs() < 1e-4, "crest flattened: {a} vs {b}");
        }
        let steep_crest: Vec<f64> = s.iter().map(|&x| 100.0 - 0.002 * (x - 200.0).powi(2)).collect();
        let sm_steep = smooth_profile_spline_core(&steep_crest, step, 1.0, 0.012, 0.0, false, false, None);
        for (a, b) in sm_steep.iter().zip(&steep_crest) {
            assert!((a - b).abs() < 1e-4, "steep crest flattened: {a} vs {b}");
        }

        let stair: Vec<f64> = s.iter().map(|&x| 100.0 + 0.08 * 30.0 * (x / 30.0).floor()).collect();
        let sm_stair = smooth_profile_spline_core(&stair, step, 1.0, 0.012, 0.35, false, false, None);
        let max_d2_raw = stair.windows(3).map(|w| ((w[0] - 2.0 * w[1] + w[2]) / 4.0).abs()).fold(0.0f64, f64::max);
        let max_d2_sm = sm_stair.windows(3).map(|w| ((w[0] - 2.0 * w[1] + w[2]) / 4.0).abs()).fold(0.0f64, f64::max);
        assert!(max_d2_sm <= 0.012 + 1e-9);
        assert!(max_d2_sm < max_d2_raw * 0.05, "d2 {max_d2_sm} vs {max_d2_raw}");
    }

    #[test]
    fn anchors_are_preserved_exactly() {
        let step = 2.0;
        let n = 81;
        let mut z: Vec<f64> = (0..n).map(|i| 100.0 + 0.05 * (i as f64 * step) + (i as f64 * 0.4).sin()).collect();
        z[0] = 101.5;
        z[30] = 104.2;
        z[n - 1] = 109.7;
        let mut mask = vec![false; n];
        mask[30] = true;
        let out = smooth_profile_spline_core(&z, step, 1.0, 0.012, 0.35, true, true, Some(&mask));
        assert!((out[0] - z[0]).abs() < 1e-12);
        assert!((out[30] - z[30]).abs() < 1e-12);
        assert!((out[n - 1] - z[n - 1]).abs() < 1e-12);
    }

    #[test]
    fn hermite_tangents_exact_on_line_and_monotone_on_step() {
        let xy: Vec<[f64; 2]> = (0..11).map(|i| [i as f64 * 4.0, 0.0]).collect();
        let z_lin: Vec<f64> = xy.iter().map(|p| 10.0 + 0.07 * p[0]).collect();
        let t_lin = hermite_tangents_core(&xy, &z_lin);
        for t in t_lin {
            assert!((t - 0.07).abs() < 1e-12);
        }
        let z_step: Vec<f64> = xy.iter().map(|p| if p[0] < 20.0 { 100.0 } else { 102.0 }).collect();
        let t_step = hermite_tangents_core(&xy, &z_step);
        assert!(t_step.iter().all(|&t| t >= -1e-12));
    }
}
