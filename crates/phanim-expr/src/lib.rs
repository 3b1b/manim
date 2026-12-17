//! Expression IR and batch evaluator for Python field functions.
//!
//! The Python side lowers a supported subset of a function's AST into the
//! JSON IR parsed here. Evaluation is deterministic `f64` math and mirrors
//! NumPy broadcasting for scalars and one-dimensional row vectors.

use serde_json::Value as Json;

/// A batch value. Element-wise operations broadcast scalars to vectors.
#[derive(Clone, Debug, PartialEq)]
pub enum Value {
    Scalar(f64),
    Vector(Vec<f64>),
    Columns(Vec<Vec<f64>>),
}

impl Value {
    fn len_hint(&self) -> Option<usize> {
        match self {
            Value::Scalar(_) => None,
            Value::Vector(v) => Some(v.len()),
            Value::Columns(cols) => cols.first().map(Vec::len),
        }
    }

    fn scalar(&self) -> Result<f64, String> {
        match self {
            Value::Scalar(v) => Ok(*v),
            _ => Err("expected a scalar value".to_string()),
        }
    }

    /// Flatten a vector or a column matrix. A scalar is repeated `rows` times.
    pub fn into_flat(self, rows: usize) -> Result<Vec<f64>, String> {
        match self {
            Value::Scalar(v) => Ok(vec![v; rows]),
            Value::Vector(v) => Ok(v),
            Value::Columns(cols) => {
                let n = cols.first().map_or(rows, Vec::len);
                let mut out = Vec::with_capacity(n * cols.len());
                for row in 0..n {
                    for col in &cols {
                        out.push(col[row]);
                    }
                }
                Ok(out)
            }
        }
    }
}

#[derive(Clone, Debug)]
enum BinKind {
    Add,
    Sub,
    Mul,
    Div,
    Pow,
    Mod,
    Lt,
    Le,
    Gt,
    Ge,
    Eq,
    Ne,
}

#[derive(Clone, Debug)]
enum UnKind {
    Neg,
    Pos,
    Not,
}

#[derive(Clone, Debug)]
struct Expr {
    op: String,
    value: f64,
    name: String,
    index: usize,
    kind: String,
    a: Option<Box<Expr>>,
    b: Option<Box<Expr>>,
    c: Option<Box<Expr>>,
    args: Vec<Expr>,
}

impl Expr {
    fn parse(json: &Json) -> Result<Self, String> {
        let obj = json
            .as_object()
            .ok_or("expression node must be an object")?;
        let op = obj
            .get("op")
            .and_then(Json::as_str)
            .ok_or("expression node needs a string 'op'")?
            .to_string();
        let value = obj.get("v").and_then(Json::as_f64).unwrap_or(0.0);
        let name = obj
            .get("name")
            .and_then(Json::as_str)
            .unwrap_or("")
            .to_string();
        let index = obj.get("index").and_then(Json::as_u64).unwrap_or(0) as usize;
        let kind = obj
            .get("kind")
            .and_then(Json::as_str)
            .unwrap_or("")
            .to_string();
        let parse_opt = |key: &str| -> Result<Option<Box<Expr>>, String> {
            match obj.get(key) {
                Some(node) => Ok(Some(Box::new(Expr::parse(node)?))),
                None => Ok(None),
            }
        };
        let mut args = Vec::new();
        if let Some(items) = obj.get("args").and_then(Json::as_array) {
            for item in items {
                args.push(Expr::parse(item)?);
            }
        }
        Ok(Expr {
            op,
            value,
            name,
            index,
            kind,
            a: parse_opt("a")?,
            b: parse_opt("b")?,
            c: parse_opt("c")?,
            args,
        })
    }

    fn eval(&self, env: &[(String, Value)], bindings: &[f64]) -> Result<Value, String> {
        match self.op.as_str() {
            "const" => Ok(Value::Scalar(self.value)),
            "var" => env
                .iter()
                .rev()
                .find(|(name, _)| *name == self.name)
                .map(|(_, value)| value.clone())
                .ok_or_else(|| format!("unknown variable '{}'", self.name)),
            "binding" => bindings
                .get(self.index)
                .copied()
                .map(Value::Scalar)
                .ok_or_else(|| format!("binding index {} is out of range", self.index)),
            "column" => {
                let value = match &self.a {
                    Some(operand) => operand.eval(env, bindings)?,
                    None => env
                        .iter()
                        .rev()
                        .find(|(name, _)| *name == self.name)
                        .map(|(_, value)| value.clone())
                        .ok_or_else(|| format!("unknown variable '{}'", self.name))?,
                };
                match value {
                    Value::Columns(cols) => {
                        let len = cols.len();
                        let index = if self.index < len {
                            self.index
                        } else {
                            return Err(format!(
                                "column index {} is out of range for width {}",
                                self.index, len
                            ));
                        };
                        Ok(Value::Vector(cols[index].clone()))
                    }
                    Value::Vector(values) => values
                        .get(self.index)
                        .copied()
                        .map(Value::Scalar)
                        .ok_or("vector index is out of range".to_string()),
                    Value::Scalar(_) => Err("cannot index a scalar".to_string()),
                }
            }
            "stack" => {
                let mut cols = Vec::with_capacity(self.args.len());
                let mut expected: Option<usize> = None;
                for item in &self.args {
                    match item.eval(env, bindings)? {
                        Value::Vector(values) => {
                            if let Some(n) = expected {
                                if n != values.len() {
                                    return Err("stack items must have the same length".to_string());
                                }
                            } else {
                                expected = Some(values.len());
                            }
                            cols.push(values);
                        }
                        Value::Scalar(v) => {
                            // A scalar item broadcasts to the other item lengths.
                            if expected.is_none() {
                                expected = Some(0);
                            }
                            cols.push(vec![v; 1]);
                        }
                        Value::Columns(_) => {
                            return Err("stack on a column matrix is not supported".to_string());
                        }
                    }
                }
                if let Some(n) = expected
                    && n != 0
                {
                    for col in cols.iter_mut() {
                        if col.len() == 1 && n != 1 {
                            let v = col[0];
                            *col = vec![v; n];
                        }
                    }
                }
                Ok(Value::Columns(cols))
            }
            "bin" => {
                let a = self
                    .a
                    .as_ref()
                    .ok_or("binary node needs 'a'")?
                    .eval(env, bindings)?;
                let b = self
                    .b
                    .as_ref()
                    .ok_or("binary node needs 'b'")?
                    .eval(env, bindings)?;
                let kind = match self.kind.as_str() {
                    "+" => BinKind::Add,
                    "-" => BinKind::Sub,
                    "*" => BinKind::Mul,
                    "/" => BinKind::Div,
                    "**" => BinKind::Pow,
                    "%" => BinKind::Mod,
                    "<" => BinKind::Lt,
                    "<=" => BinKind::Le,
                    ">" => BinKind::Gt,
                    ">=" => BinKind::Ge,
                    "==" => BinKind::Eq,
                    "!=" => BinKind::Ne,
                    other => return Err(format!("unknown binary operator '{other}'")),
                };
                elementwise_binary(&a, &b, &kind)
            }
            "un" => {
                let a = self
                    .a
                    .as_ref()
                    .ok_or("unary node needs 'a'")?
                    .eval(env, bindings)?;
                let kind = match self.kind.as_str() {
                    "-" => UnKind::Neg,
                    "+" => UnKind::Pos,
                    "not" => UnKind::Not,
                    other => return Err(format!("unknown unary operator '{other}'")),
                };
                map_unary(&a, &kind)
            }
            "bool" => {
                let a = self
                    .a
                    .as_ref()
                    .ok_or("bool node needs 'a'")?
                    .eval(env, bindings)?;
                let b = self
                    .b
                    .as_ref()
                    .ok_or("bool node needs 'b'")?
                    .eval(env, bindings)?;
                let is_and = match self.kind.as_str() {
                    "and" => true,
                    "or" => false,
                    other => return Err(format!("unknown boolean operator '{other}'")),
                };
                elementwise_where_bool(&a, &b, is_and)
            }
            "where" => {
                let cond = self
                    .a
                    .as_ref()
                    .ok_or("where node needs 'a'")?
                    .eval(env, bindings)?;
                let yes = self
                    .b
                    .as_ref()
                    .ok_or("where node needs 'b'")?
                    .eval(env, bindings)?;
                let no = self
                    .c
                    .as_ref()
                    .ok_or("where node needs 'c'")?
                    .eval(env, bindings)?;
                elementwise_where(&cond, &yes, &no)
            }
            "call" => {
                let mut args = Vec::with_capacity(self.args.len());
                for arg in &self.args {
                    args.push(arg.eval(env, bindings)?);
                }
                evaluate_call(&self.name, &args)
            }
            other => Err(format!("unknown expression op '{other}'")),
        }
    }
}

fn binary_op(kind: &BinKind, a: f64, b: f64) -> f64 {
    match kind {
        BinKind::Add => a + b,
        BinKind::Sub => a - b,
        BinKind::Mul => a * b,
        BinKind::Div => a / b,
        BinKind::Pow => a.powf(b),
        BinKind::Mod => a % b,
        BinKind::Lt => f64::from(a < b),
        BinKind::Le => f64::from(a <= b),
        BinKind::Gt => f64::from(a > b),
        BinKind::Ge => f64::from(a >= b),
        BinKind::Eq => f64::from(a == b),
        BinKind::Ne => f64::from(a != b),
    }
}

fn elementwise_binary(a: &Value, b: &Value, kind: &BinKind) -> Result<Value, String> {
    match (a, b) {
        (Value::Scalar(x), Value::Scalar(y)) => Ok(Value::Scalar(binary_op(kind, *x, *y))),
        (Value::Vector(x), Value::Vector(y)) => {
            if x.len() != y.len() {
                return Err(format!("shape mismatch: {} vs {}", x.len(), y.len()));
            }
            Ok(Value::Vector(
                x.iter()
                    .zip(y)
                    .map(|(a, b)| binary_op(kind, *a, *b))
                    .collect(),
            ))
        }
        (Value::Vector(x), Value::Scalar(y)) => Ok(Value::Vector(
            x.iter().map(|a| binary_op(kind, *a, *y)).collect(),
        )),
        (Value::Scalar(x), Value::Vector(y)) => Ok(Value::Vector(
            y.iter().map(|b| binary_op(kind, *x, *b)).collect(),
        )),
        _ => Err("unsupported operand shape for an element-wise operation".to_string()),
    }
}

fn map_unary(a: &Value, kind: &UnKind) -> Result<Value, String> {
    let op = |v: f64| match kind {
        UnKind::Neg => -v,
        UnKind::Pos => v,
        UnKind::Not => f64::from(v == 0.0),
    };
    match a {
        Value::Scalar(v) => Ok(Value::Scalar(op(*v))),
        Value::Vector(v) => Ok(Value::Vector(v.iter().map(|x| op(*x)).collect())),
        Value::Columns(_) => Err("unsupported unary operand shape".to_string()),
    }
}

fn elementwise_where_bool(a: &Value, b: &Value, is_and: bool) -> Result<Value, String> {
    let combine = |x: f64, y: f64| -> f64 {
        let truth = |v: f64| v != 0.0;
        let result = if is_and {
            truth(x) && truth(y)
        } else {
            truth(x) || truth(y)
        };
        f64::from(result)
    };
    match (a, b) {
        (Value::Scalar(x), Value::Scalar(y)) => Ok(Value::Scalar(combine(*x, *y))),
        (Value::Vector(x), Value::Vector(y)) => {
            if x.len() != y.len() {
                return Err(format!("shape mismatch: {} vs {}", x.len(), y.len()));
            }
            Ok(Value::Vector(
                x.iter().zip(y).map(|(a, b)| combine(*a, *b)).collect(),
            ))
        }
        (Value::Vector(x), Value::Scalar(y)) => {
            Ok(Value::Vector(x.iter().map(|a| combine(*a, *y)).collect()))
        }
        (Value::Scalar(x), Value::Vector(y)) => {
            Ok(Value::Vector(y.iter().map(|b| combine(*x, *b)).collect()))
        }
        _ => Err("unsupported boolean operand shape".to_string()),
    }
}

fn elementwise_where(cond: &Value, yes: &Value, no: &Value) -> Result<Value, String> {
    // Coerce all operands to a common shape (scalar or vector).
    let n = cond.len_hint().or_else(|| yes.len_hint()).or(no.len_hint());
    let Some(n) = n else {
        let c = cond.scalar()?;
        let result = if c != 0.0 {
            yes.scalar()?
        } else {
            no.scalar()?
        };
        return Ok(Value::Scalar(result));
    };
    let to_vec = |value: &Value| -> Result<Vec<f64>, String> {
        match value {
            Value::Scalar(v) => Ok(vec![*v; n]),
            Value::Vector(v) if v.len() == n => Ok(v.clone()),
            Value::Vector(v) => Err(format!("shape mismatch: {} vs {}", v.len(), n)),
            Value::Columns(_) => Err("where does not support column matrices".to_string()),
        }
    };
    let c = to_vec(cond)?;
    let y = to_vec(yes)?;
    let z = to_vec(no)?;
    Ok(Value::Vector(
        (0..n)
            .map(|i| if c[i] != 0.0 { y[i] } else { z[i] })
            .collect(),
    ))
}

fn evaluate_call(name: &str, args: &[Value]) -> Result<Value, String> {
    let unary = |f: fn(f64) -> f64| -> Result<Value, String> {
        if args.len() != 1 {
            return Err(format!("'{name}' needs 1 argument"));
        }
        match &args[0] {
            Value::Scalar(v) => Ok(Value::Scalar(f(*v))),
            Value::Vector(v) => Ok(Value::Vector(v.iter().map(|x| f(*x)).collect())),
            Value::Columns(_) => Err(format!("'{name}' does not support a matrix")),
        }
    };
    let binary = |f: fn(f64, f64) -> f64| -> Result<Value, String> {
        if args.len() != 2 {
            return Err(format!("'{name}' needs 2 arguments"));
        }
        // Reuse the binary element-wise machinery with a synthetic kind.
        let apply = |a: f64, b: f64| f(a, b);
        match (&args[0], &args[1]) {
            (Value::Scalar(a), Value::Scalar(b)) => Ok(Value::Scalar(apply(*a, *b))),
            (Value::Vector(a), Value::Vector(b)) => {
                if a.len() != b.len() {
                    return Err(format!("shape mismatch: {} vs {}", a.len(), b.len()));
                }
                Ok(Value::Vector(
                    a.iter().zip(b).map(|(x, y)| apply(*x, *y)).collect(),
                ))
            }
            (Value::Vector(a), Value::Scalar(b)) => {
                Ok(Value::Vector(a.iter().map(|x| apply(*x, *b)).collect()))
            }
            (Value::Scalar(a), Value::Vector(b)) => {
                Ok(Value::Vector(b.iter().map(|y| apply(*a, *y)).collect()))
            }
            _ => Err(format!("'{name}' does not support a matrix")),
        }
    };
    match name {
        "sin" => unary(f64::sin),
        "cos" => unary(f64::cos),
        "tan" => unary(f64::tan),
        "asin" | "arcsin" => unary(f64::asin),
        "acos" | "arccos" => unary(f64::acos),
        "atan" | "arctan" => unary(f64::atan),
        "sinh" => unary(f64::sinh),
        "cosh" => unary(f64::cosh),
        "tanh" => unary(f64::tanh),
        "exp" => unary(f64::exp),
        "log" | "ln" => unary(f64::ln),
        "log10" => unary(f64::log10),
        "sqrt" => unary(f64::sqrt),
        "abs" | "fabs" => unary(f64::abs),
        "floor" => unary(f64::floor),
        "ceil" => unary(f64::ceil),
        "square" => unary(|v| v * v),
        "sign" => unary(|v| {
            if v > 0.0 {
                1.0
            } else if v < 0.0 {
                -1.0
            } else {
                0.0
            }
        }),
        "radians" | "deg2rad" => unary(|v| v.to_radians()),
        "degrees" | "rad2deg" => unary(|v| v.to_degrees()),
        "hypot" => binary(f64::hypot),
        "atan2" | "arctan2" => binary(f64::atan2),
        "power" => binary(|a, b| a.powf(b)),
        "minimum" => binary(f64::min),
        "maximum" => binary(f64::max),
        "clip" => {
            if args.len() != 3 {
                return Err("'clip' needs 3 arguments".to_string());
            }
            let a = &args[0];
            let low = &args[1];
            let high = &args[2];
            // Use where(where(a < low, low, a) > high, high, ...).
            let lower = elementwise_binary(a, low, &BinKind::Lt)?;
            let raised = elementwise_where(&lower, low, a)?;
            let upper = elementwise_binary(&raised, high, &BinKind::Gt)?;
            elementwise_where(&upper, high, &raised)
        }
        other => Err(format!("unknown function '{other}'")),
    }
}

/// A compiled expression program in JSON IR form.
#[derive(Clone, Debug)]
pub struct ExprProgram {
    params: Vec<String>,
    locals: Vec<(String, Expr)>,
    result: Expr,
    binding_count: usize,
}

impl ExprProgram {
    /// Parse a program from the JSON IR produced by the Python lowerer.
    pub fn from_json(source: &str) -> Result<Self, String> {
        let json: Json = serde_json::from_str(source).map_err(|e| format!("bad IR JSON: {e}"))?;
        let obj = json.as_object().ok_or("program must be a JSON object")?;
        let params = obj
            .get("params")
            .and_then(Json::as_array)
            .ok_or("program needs 'params' array")?
            .iter()
            .map(|item| {
                item.as_str()
                    .map(str::to_string)
                    .ok_or_else(|| "parameter names must be strings".to_string())
            })
            .collect::<Result<Vec<_>, _>>()?;
        let binding_count = obj.get("binding_count").and_then(Json::as_u64).unwrap_or(0) as usize;
        let mut locals = Vec::new();
        if let Some(items) = obj.get("locals").and_then(Json::as_array) {
            for item in items {
                let item_obj = item.as_object().ok_or("local must be an object")?;
                let name = item_obj
                    .get("name")
                    .and_then(Json::as_str)
                    .ok_or("local needs a name")?
                    .to_string();
                let expr_json = item_obj.get("expr").ok_or("local needs an expr")?;
                locals.push((name, Expr::parse(expr_json)?));
            }
        }
        let result = Expr::parse(obj.get("result").ok_or("program needs 'result'")?)?;
        Ok(Self {
            params,
            locals,
            result,
            binding_count,
        })
    }

    /// Parameter names in function-signature order.
    pub fn params(&self) -> &[String] {
        &self.params
    }

    /// Number of dynamic binding values the program references.
    pub fn binding_count(&self) -> usize {
        self.binding_count
    }

    /// Evaluate with already-prepared parameter values.
    pub fn eval(&self, inputs: &[Value], bindings: &[f64]) -> Result<Value, String> {
        if inputs.len() != self.params.len() {
            return Err(format!(
                "expected {} inputs, got {}",
                self.params.len(),
                inputs.len()
            ));
        }
        let mut env: Vec<(String, Value)> = self
            .params
            .iter()
            .cloned()
            .zip(inputs.iter().cloned())
            .collect();
        for (name, expr) in &self.locals {
            let value = expr.eval(&env, bindings)?;
            env.push((name.clone(), value));
        }
        self.result.eval(&env, bindings)
    }

    /// Evaluate a vector field `(N, dim) -> (N, dim)` through the first parameter.
    pub fn eval_vector_field(
        &self,
        coords: &[f64],
        dim: usize,
        bindings: &[f64],
    ) -> Result<Vec<f64>, String> {
        if self.params.len() != 1 {
            return Err(format!(
                "vector field program needs 1 parameter, has {}",
                self.params.len()
            ));
        }
        if dim == 0 || !coords.len().is_multiple_of(dim) {
            return Err(format!(
                "coordinate buffer length {} is not divisible by dimension {dim}",
                coords.len()
            ));
        }
        let rows = coords.len() / dim;
        let mut columns = vec![Vec::with_capacity(rows); dim];
        for row in 0..rows {
            for col in 0..dim {
                columns[col].push(coords[row * dim + col]);
            }
        }
        let result = self.eval(&[Value::Columns(columns)], bindings)?;
        match result {
            Value::Columns(cols) => {
                if cols.len() != dim {
                    return Err(format!(
                        "field returned width {}, expected {dim}",
                        cols.len()
                    ));
                }
                if cols.iter().any(|col| col.len() != rows) {
                    return Err("field returned ragged columns".to_string());
                }
                let mut flat = Vec::with_capacity(coords.len());
                for row in 0..rows {
                    for col in &cols {
                        flat.push(col[row]);
                    }
                }
                Ok(flat)
            }
            other => Err(format!(
                "vector field must return stacked columns, got {other:?}"
            )),
        }
    }

    /// Sample a scalar grid program `func(x, y, z)` on a Cartesian grid.
    ///
    /// Grid points are ordered with z fastest, then y, then x, matching
    /// `numpy.meshgrid(..., indexing="ij")` flattened in C order. Large grids
    /// are split into contiguous chunks across CPU threads; every chunk writes
    /// to a fixed output position, so results stay deterministic.
    pub fn eval_grid(
        &self,
        xs: &[f64],
        ys: &[f64],
        zs: &[f64],
        bindings: &[f64],
    ) -> Result<Vec<f64>, String> {
        if self.params.len() != 3 {
            return Err(format!(
                "grid program needs 3 parameters, has {}",
                self.params.len()
            ));
        }
        let nx = xs.len();
        let ny = ys.len();
        let nz = zs.len();
        let rows = nx * ny * nz;
        if rows < 8192 {
            return self.eval_grid_range(xs, ys, zs, bindings, 0, rows);
        }
        let available = std::thread::available_parallelism()
            .map(std::num::NonZeroUsize::get)
            .unwrap_or(1);
        let threads = available.min(rows.div_ceil(4096)).max(1);
        if threads <= 1 {
            return self.eval_grid_range(xs, ys, zs, bindings, 0, rows);
        }
        let chunk = rows.div_ceil(threads);
        let mut results: Vec<Result<Vec<f64>, String>> = Vec::new();
        std::thread::scope(|scope| {
            let mut handles = Vec::new();
            let mut start = 0;
            while start < rows {
                let end = (start + chunk).min(rows);
                handles.push(
                    scope.spawn(move || self.eval_grid_range(xs, ys, zs, bindings, start, end)),
                );
                start = end;
            }
            for handle in handles {
                results.push(
                    handle.join().unwrap_or_else(|_| {
                        Err("grid evaluation worker thread panicked".to_string())
                    }),
                );
            }
        });
        let mut output = Vec::with_capacity(rows);
        for result in results {
            output.extend(result?);
        }
        Ok(output)
    }

    fn eval_grid_range(
        &self,
        xs: &[f64],
        ys: &[f64],
        zs: &[f64],
        bindings: &[f64],
        start: usize,
        end: usize,
    ) -> Result<Vec<f64>, String> {
        let ny = ys.len();
        let nz = zs.len();
        let count = end - start;
        let mut x = Vec::with_capacity(count);
        let mut y = Vec::with_capacity(count);
        let mut z = Vec::with_capacity(count);
        for row in start..end {
            let iz = row % nz;
            let tmp = row / nz;
            let iy = tmp % ny;
            let ix = tmp / ny;
            x.push(xs[ix]);
            y.push(ys[iy]);
            z.push(zs[iz]);
        }
        let result = self.eval(
            &[Value::Vector(x), Value::Vector(y), Value::Vector(z)],
            bindings,
        )?;
        match result {
            Value::Scalar(v) => Ok(vec![v; count]),
            Value::Vector(values) => {
                if values.len() == count {
                    Ok(values)
                } else if values.len() == 1 {
                    Ok(vec![values[0]; count])
                } else {
                    Err(format!(
                        "grid field returned {} values, expected {count}",
                        values.len()
                    ))
                }
            }
            Value::Columns(_) => Err("grid field must return a scalar array".to_string()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn program(json: &str) -> ExprProgram {
        ExprProgram::from_json(json).expect("program parses")
    }

    #[test]
    fn evaluates_vector_field() {
        let json = r#"{
            "params": ["coords"],
            "binding_count": 1,
            "locals": [
                {"name": "x", "expr": {"op": "column", "name": "coords", "index": 0}},
                {"name": "y", "expr": {"op": "column", "name": "coords", "index": 1}},
                {"name": "off", "expr": {"op": "binding", "index": 0}}
            ],
            "result": {
                "op": "stack",
                "args": [
                    {"op": "bin", "kind": "*", "a": {"op": "var", "name": "y"}, "b": {"op": "var", "name": "off"}},
                    {"op": "un", "kind": "-", "a": {"op": "var", "name": "x"}}
                ]
            }
        }"#;
        let prog = program(json);
        let out = prog
            .eval_vector_field(&[1.0, 2.0, 3.0, 4.0], 2, &[2.0])
            .unwrap();
        assert_eq!(out, vec![4.0, -1.0, 8.0, -3.0]);
    }

    #[test]
    fn evaluates_grid_program() {
        let json = r#"{
            "params": ["x", "y", "z"],
            "binding_count": 0,
            "locals": [],
            "result": {
                "op": "bin", "kind": "+",
                "a": {"op": "bin", "kind": "+",
                      "a": {"op": "bin", "kind": "*", "a": {"op": "var", "name": "x"}, "b": {"op": "var", "name": "x"}},
                      "b": {"op": "bin", "kind": "*", "a": {"op": "var", "name": "y"}, "b": {"op": "var", "name": "y"}}},
                "b": {"op": "bin", "kind": "*", "a": {"op": "var", "name": "z"}, "b": {"op": "var", "name": "z"}}
            }
        }"#;
        let prog = program(json);
        let out = prog
            .eval_grid(&[0.0, 1.0], &[0.0, 2.0], &[0.0, 3.0], &[])
            .unwrap();
        assert_eq!(out, vec![0.0, 9.0, 4.0, 13.0, 1.0, 10.0, 5.0, 14.0]);
    }

    #[test]
    fn rejects_malformed_ir() {
        assert!(ExprProgram::from_json("{}").is_err());
        assert!(ExprProgram::from_json("not json").is_err());
        let prog = program(r#"{"params":["x"],"locals":[],"result":{"op":"missing"}}"#);
        assert!(prog.eval(&[Value::Scalar(1.0)], &[]).is_err());
    }
}
