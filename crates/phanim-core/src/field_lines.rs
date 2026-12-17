//! Field-line tracing kernels for `FieldLines`.
//!
//! The accurate fixed-step RK4 solver and the fast adaptive RK4 solver are
//! direct ports of `phanimlib/mobject/vector_field.py`. Stop rules, loop order
//! and constants must stay equal to the Python reference so both engines give
//! the same paths within floating-point tolerance.

const FAST_MAX_STEP: f64 = 0.5;
const FAST_MIN_STEP: f64 = 0.01;
const FAST_INITIAL_STEP: f64 = 0.1;
const FAST_MAX_TURN: f64 = std::f64::consts::PI / 4.5; // 40 degrees
const FAST_TARGET_TURN: f64 = std::f64::consts::PI / 18.0; // 10 degrees

/// Solver settings for one `FieldLines` instance.
#[derive(Clone, Debug)]
pub struct FieldTraceConfig {
    pub quality_is_fast: bool,
    pub step_size: f64,
    pub max_steps: usize,
    pub max_length: Option<f64>,
    pub min_magnitude: f64,
    pub range_low: Vec<f64>,
    pub range_high: Vec<f64>,
}

/// Linear coordinate-system map cached by the Python `FieldLines` facade.
///
/// `basis_t` has shape `(dim, 3)` row-major, `pinv_t` has shape `(3, dim)`
/// row-major, `point_offset` has length 3 and `coord_offset` length `dim`.
#[derive(Clone, Debug)]
pub struct AffineMapping {
    pub dim: usize,
    pub basis_t: Vec<f64>,
    pub pinv_t: Vec<f64>,
    pub point_offset: [f64; 3],
    pub coord_offset: Vec<f64>,
}

impl AffineMapping {
    pub fn new(
        dim: usize,
        basis_t: Vec<f64>,
        pinv_t: Vec<f64>,
        point_offset: [f64; 3],
        coord_offset: Vec<f64>,
    ) -> Result<Self, String> {
        if dim == 0 {
            return Err("affine mapping needs at least one coordinate dimension".to_string());
        }
        if basis_t.len() != dim * 3 || pinv_t.len() != 3 * dim || coord_offset.len() != dim {
            return Err("affine mapping arrays have inconsistent shapes".to_string());
        }
        Ok(Self {
            dim,
            basis_t,
            pinv_t,
            point_offset,
            coord_offset,
        })
    }
}

/// Result of tracing every initial row.
#[derive(Clone, Debug)]
pub struct TraceOutput {
    pub paths: Vec<Vec<[f64; 3]>>,
    pub magnitudes: Vec<Vec<f64>>,
}

/// Evaluates the field in coordinate space.
///
/// Receives row-major coordinates of shape `(rows, dim)` and must return
/// row-major field vectors of the same shape.
pub type FieldEvaluator<'a> = dyn FnMut(&[f64], usize) -> Result<Vec<f64>, String> + 'a;

struct FieldSample {
    units: Vec<[f64; 3]>,
    speeds: Vec<f64>,
    coords: Vec<f64>,
}

fn field_at_points(
    points: &[[f64; 3]],
    affine: &AffineMapping,
    evaluator: &mut FieldEvaluator<'_>,
) -> Result<FieldSample, String> {
    let n = points.len();
    let dim = affine.dim;
    let mut coords = vec![0.0; n * dim];
    for (row, point) in points.iter().enumerate() {
        for (d, &offset) in affine.coord_offset.iter().enumerate() {
            let mut value = offset;
            for (axis, &p) in point.iter().enumerate() {
                value += p * affine.pinv_t[axis * dim + d];
            }
            coords[row * dim + d] = value;
        }
    }
    let out = evaluator(&coords, dim)?;
    if out.len() != n * dim {
        return Err(format!(
            "field returned {} values, expected {}",
            out.len(),
            n * dim
        ));
    }
    let mut units = vec![[0.0_f64; 3]; n];
    let mut speeds = vec![0.0_f64; n];
    for row in 0..n {
        let base = row * dim;
        let mut vector = [0.0_f64; 3];
        for d in 0..dim {
            let component = out[base + d];
            for (axis, slot) in vector.iter_mut().enumerate() {
                *slot += component * affine.basis_t[d * 3 + axis];
            }
        }
        let speed = (vector[0] * vector[0] + vector[1] * vector[1] + vector[2] * vector[2]).sqrt();
        speeds[row] = speed;
        if speed > 0.0 {
            units[row] = [vector[0] / speed, vector[1] / speed, vector[2] / speed];
        }
    }
    Ok(FieldSample {
        units,
        speeds,
        coords,
    })
}

fn inside_ranges(coords: &[f64], row: usize, config: &FieldTraceConfig) -> bool {
    let dim = config.range_low.len();
    let base = row * dim;
    for d in 0..dim {
        let value = coords[base + d];
        if value < config.range_low[d] - 1e-9 || value > config.range_high[d] + 1e-9 {
            return false;
        }
    }
    true
}

fn add_scaled(point: [f64; 3], delta: [f64; 3], factor: f64) -> [f64; 3] {
    [
        point[0] + delta[0] * factor,
        point[1] + delta[1] * factor,
        point[2] + delta[2] * factor,
    ]
}

fn rk4_body(
    points: &[[f64; 3]],
    k1: &[[f64; 3]],
    signed_h: &[f64],
    affine: &AffineMapping,
    evaluator: &mut FieldEvaluator<'_>,
) -> Result<(Vec<[f64; 3]>, FieldSample), String> {
    let n = points.len();
    let mut stage = Vec::with_capacity(n);
    for i in 0..n {
        stage.push(add_scaled(points[i], k1[i], 0.5 * signed_h[i]));
    }
    let k2 = field_at_points(&stage, affine, evaluator)?.units;
    for i in 0..n {
        stage[i] = add_scaled(points[i], k2[i], 0.5 * signed_h[i]);
    }
    let k3 = field_at_points(&stage, affine, evaluator)?.units;
    for i in 0..n {
        stage[i] = add_scaled(points[i], k3[i], signed_h[i]);
    }
    let k4 = field_at_points(&stage, affine, evaluator)?.units;
    let mut new_points = Vec::with_capacity(n);
    for i in 0..n {
        let factor = signed_h[i] / 6.0;
        let mut point = [0.0; 3];
        for axis in 0..3 {
            point[axis] = points[i][axis]
                + factor * (k1[i][axis] + 2.0 * k2[i][axis] + 2.0 * k3[i][axis] + k4[i][axis]);
        }
        new_points.push(point);
    }
    let last = field_at_points(&new_points, affine, evaluator)?;
    Ok((new_points, last))
}

fn trace_accurate(
    initial_points: &[[f64; 3]],
    signs: &[f64],
    config: &FieldTraceConfig,
    affine: &AffineMapping,
    evaluator: &mut FieldEvaluator<'_>,
    step_abs: f64,
) -> Result<TraceOutput, String> {
    let n_rows = initial_points.len();
    let initial = field_at_points(initial_points, affine, evaluator)?;
    let mut paths: Vec<Vec<[f64; 3]>> = initial_points.iter().map(|p| vec![*p]).collect();
    let mut magnitudes: Vec<Vec<f64>> = initial.speeds.iter().map(|speed| vec![*speed]).collect();

    let mut active: Vec<usize> = (0..n_rows)
        .filter(|&i| initial.speeds[i] > config.min_magnitude)
        .collect();
    if active.is_empty() {
        return Ok(TraceOutput { paths, magnitudes });
    }
    let mut points: Vec<[f64; 3]> = active.iter().map(|&i| initial_points[i]).collect();
    let mut active_signs: Vec<f64> = active.iter().map(|&i| signs[i]).collect();
    let mut k1: Vec<[f64; 3]> = active.iter().map(|&i| initial.units[i]).collect();
    let mut lengths = vec![0.0_f64; active.len()];

    for _ in 0..config.max_steps {
        if active.is_empty() {
            break;
        }
        let signed_step: Vec<f64> = active_signs.iter().map(|sign| step_abs * sign).collect();
        let (new_points, sample) = rk4_body(&points, &k1, &signed_step, affine, evaluator)?;
        let keep: Vec<bool> = (0..active.len())
            .map(|local| {
                if !inside_ranges(&sample.coords, local, config) {
                    return false;
                }
                if sample.speeds[local] <= config.min_magnitude {
                    return false;
                }
                if let Some(max_length) = config.max_length
                    && lengths[local] + step_abs > max_length + 1e-12
                {
                    return false;
                }
                true
            })
            .collect();
        if !keep.iter().any(|&k| k) {
            break;
        }
        for local in 0..active.len() {
            if !keep[local] {
                continue;
            }
            let index = active[local];
            paths[index].push(new_points[local]);
            magnitudes[index].push(sample.speeds[local]);
        }
        let kept: Vec<usize> = (0..active.len()).filter(|&local| keep[local]).collect();
        active = kept.iter().map(|&local| active[local]).collect();
        points = kept.iter().map(|&local| new_points[local]).collect();
        active_signs = kept.iter().map(|&local| active_signs[local]).collect();
        k1 = kept.iter().map(|&local| sample.units[local]).collect();
        lengths = kept
            .iter()
            .map(|&local| lengths[local] + step_abs)
            .collect();
    }
    Ok(TraceOutput { paths, magnitudes })
}

fn trace_adaptive(
    initial_points: &[[f64; 3]],
    signs: &[f64],
    config: &FieldTraceConfig,
    affine: &AffineMapping,
    evaluator: &mut FieldEvaluator<'_>,
) -> Result<TraceOutput, String> {
    let n_rows = initial_points.len();
    let initial = field_at_points(initial_points, affine, evaluator)?;
    let mut paths: Vec<Vec<[f64; 3]>> = initial_points.iter().map(|p| vec![*p]).collect();
    let mut magnitudes: Vec<Vec<f64>> = initial.speeds.iter().map(|speed| vec![*speed]).collect();

    let mut budget = config.step_size * config.max_steps as f64;
    if let Some(max_length) = config.max_length {
        budget = budget.min(max_length);
    }
    let start_h = FAST_INITIAL_STEP.min(FAST_MAX_STEP).min(budget);
    let mut active: Vec<usize> = (0..n_rows)
        .filter(|&i| initial.speeds[i] > config.min_magnitude)
        .collect();
    if active.is_empty() || config.max_steps == 0 || start_h < FAST_MIN_STEP {
        return Ok(TraceOutput { paths, magnitudes });
    }

    let mut points: Vec<[f64; 3]> = active.iter().map(|&i| initial_points[i]).collect();
    let mut active_signs: Vec<f64> = active.iter().map(|&i| signs[i]).collect();
    let mut k1: Vec<[f64; 3]> = active.iter().map(|&i| initial.units[i]).collect();
    let mut active_h = vec![start_h; active.len()];
    let mut lengths = vec![0.0_f64; active.len()];
    let mut steps = vec![0_usize; active.len()];

    loop {
        if active.is_empty() {
            break;
        }
        let current_h = active_h.clone();
        let signed_h: Vec<f64> = current_h
            .iter()
            .zip(&active_signs)
            .map(|(h, sign)| h * sign)
            .collect();
        let (new_points, sample) = rk4_body(&points, &k1, &signed_h, affine, evaluator)?;

        let mut keep = vec![false; active.len()];
        let mut new_lengths = vec![0.0_f64; active.len()];
        let mut turns = vec![0.0_f64; active.len()];
        for local in 0..active.len() {
            new_lengths[local] = lengths[local] + current_h[local];
            let dot = k1[local][0] * sample.units[local][0]
                + k1[local][1] * sample.units[local][1]
                + k1[local][2] * sample.units[local][2];
            let turn = dot.clamp(-1.0, 1.0).acos();
            turns[local] = turn;
            keep[local] = inside_ranges(&sample.coords, local, config)
                && sample.speeds[local] > config.min_magnitude
                && new_lengths[local] <= budget + 1e-12
                && turn <= FAST_MAX_TURN + 1e-12
                && steps[local] < config.max_steps;
        }
        if !keep.iter().any(|&k| k) {
            break;
        }
        for local in 0..active.len() {
            if !keep[local] {
                continue;
            }
            let index = active[local];
            paths[index].push(new_points[local]);
            magnitudes[index].push(sample.speeds[local]);
        }

        let mut advance = vec![false; active.len()];
        let mut next_h = vec![0.0_f64; active.len()];
        for local in 0..active.len() {
            let ratio = if turns[local] > 1e-12 {
                FAST_TARGET_TURN / turns[local]
            } else {
                2.0
            };
            let ratio = ratio.clamp(0.5, 2.0);
            let raw_next_h = current_h[local] * ratio;
            let mut candidate = raw_next_h.clamp(FAST_MIN_STEP, FAST_MAX_STEP);
            let remaining = budget - new_lengths[local];
            candidate = candidate.min(remaining);
            next_h[local] = candidate;
            advance[local] = keep[local]
                && raw_next_h > FAST_MIN_STEP + 1e-12
                && remaining >= FAST_MIN_STEP - 1e-12
                && (steps[local] + 1) < config.max_steps;
        }
        if !advance.iter().any(|&a| a) {
            break;
        }
        let chosen: Vec<usize> = (0..active.len()).filter(|&local| advance[local]).collect();
        active = chosen.iter().map(|&local| active[local]).collect();
        points = chosen.iter().map(|&local| new_points[local]).collect();
        active_signs = chosen.iter().map(|&local| active_signs[local]).collect();
        k1 = chosen.iter().map(|&local| sample.units[local]).collect();
        active_h = chosen.iter().map(|&local| next_h[local]).collect();
        lengths = chosen.iter().map(|&local| new_lengths[local]).collect();
        steps = chosen.iter().map(|&local| steps[local] + 1).collect();
    }
    Ok(TraceOutput { paths, magnitudes })
}

/// Trace all initial rows. `step_abs_override` forces fixed-step accuracy with
/// a caller-provided step, used by `FieldLines.integrate(step)`.
pub fn trace_field_lines(
    initial_points: &[[f64; 3]],
    signs: &[f64],
    config: &FieldTraceConfig,
    affine: &AffineMapping,
    evaluator: &mut FieldEvaluator<'_>,
    step_abs_override: Option<f64>,
) -> Result<TraceOutput, String> {
    if initial_points.len() != signs.len() {
        return Err(format!(
            "got {} initial points but {} signs",
            initial_points.len(),
            signs.len()
        ));
    }
    if config.range_low.len() != affine.dim || config.range_high.len() != affine.dim {
        return Err("range arrays do not match the coordinate dimension".to_string());
    }
    if config.quality_is_fast && step_abs_override.is_none() {
        trace_adaptive(initial_points, signs, config, affine, evaluator)
    } else {
        let step_abs = step_abs_override.unwrap_or(config.step_size.abs());
        trace_accurate(initial_points, signs, config, affine, evaluator, step_abs)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn identity_affine() -> AffineMapping {
        // 2D flat plane: point = (x, y, 0), coordinate = (x, y).
        AffineMapping::new(
            2,
            vec![1.0, 0.0, 0.0, 0.0, 1.0, 0.0],
            vec![1.0, 0.0, 0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 0.0],
            vec![0.0, 0.0],
        )
        .unwrap()
    }

    fn config(step_size: f64, max_steps: usize, fast: bool) -> FieldTraceConfig {
        FieldTraceConfig {
            quality_is_fast: fast,
            step_size,
            max_steps,
            max_length: None,
            min_magnitude: 0.0,
            range_low: vec![-3.0, -3.0],
            range_high: vec![3.0, 3.0],
        }
    }

    #[test]
    fn rotation_field_traces_a_circle() {
        let affine = identity_affine();
        let cfg = config(0.01, 40, false);
        let initial = [[1.0, 0.0, 0.0]];
        let signs = [1.0];
        let mut evaluator = |coords: &[f64], dim: usize| -> Result<Vec<f64>, String> {
            assert_eq!(dim, 2);
            let mut out = Vec::with_capacity(coords.len());
            for row in coords.chunks_exact(dim) {
                out.push(-row[1]);
                out.push(row[0]);
            }
            Ok(out)
        };
        let result =
            trace_field_lines(&initial, &signs, &cfg, &affine, &mut evaluator, None).unwrap();
        assert_eq!(result.paths.len(), 1);
        for point in &result.paths[0] {
            let radius = (point[0] * point[0] + point[1] * point[1]).sqrt();
            assert!((radius - 1.0).abs() < 1e-6);
        }
        assert_eq!(result.paths[0].len(), 41);
        assert_eq!(result.magnitudes[0].len(), 41);
    }

    #[test]
    fn adaptive_solver_keeps_the_length_budget() {
        let affine = identity_affine();
        let cfg = config(0.02, 100, true);
        let initial = [[1.0, 0.0, 0.0], [0.0, 0.0, 0.0]];
        let signs = [1.0, 1.0];
        let mut evaluator = |coords: &[f64], _dim: usize| -> Result<Vec<f64>, String> {
            let mut out = Vec::with_capacity(coords.len());
            for row in coords.chunks_exact(2) {
                out.push(-row[1]);
                out.push(row[0]);
            }
            Ok(out)
        };
        let result =
            trace_field_lines(&initial, &signs, &cfg, &affine, &mut evaluator, None).unwrap();
        let path = &result.paths[0];
        let mut total = 0.0;
        for pair in path.windows(2) {
            let dx = pair[1][0] - pair[0][0];
            let dy = pair[1][1] - pair[0][1];
            total += (dx * dx + dy * dy).sqrt();
        }
        assert!(total <= 2.0 + 1e-9);
        assert_eq!(result.paths[1].len(), 1);
    }

    #[test]
    fn malformed_shape_is_reported() {
        let affine = identity_affine();
        let cfg = config(0.1, 2, false);
        let initial = [[1.0, 0.0, 0.0]];
        let signs = [1.0];
        let mut evaluator =
            |_coords: &[f64], _dim: usize| -> Result<Vec<f64>, String> { Ok(vec![1.0]) };
        assert!(trace_field_lines(&initial, &signs, &cfg, &affine, &mut evaluator, None).is_err());
    }
}
