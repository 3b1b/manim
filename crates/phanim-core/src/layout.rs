//! Structured record layout descriptors and WGSL layout code generation.

use serde_json::Value as Json;

use crate::error::CoreError;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ScalarKind {
    F16,
    F32,
    F64,
    I8,
    U8,
    I16,
    U16,
    I32,
    U32,
}

impl ScalarKind {
    fn parse(name: &str) -> Result<Self, CoreError> {
        match name {
            "f16" => Ok(Self::F16),
            "f32" => Ok(Self::F32),
            "f64" => Ok(Self::F64),
            "i8" => Ok(Self::I8),
            "u8" => Ok(Self::U8),
            "i16" => Ok(Self::I16),
            "u16" => Ok(Self::U16),
            "i32" => Ok(Self::I32),
            "u32" => Ok(Self::U32),
            other => Err(CoreError::value_error(format!(
                "unknown scalar kind '{other}'"
            ))),
        }
    }

    pub fn size_bytes(self) -> usize {
        match self {
            Self::I8 | Self::U8 => 1,
            Self::F16 | Self::I16 | Self::U16 => 2,
            Self::F32 | Self::I32 | Self::U32 => 4,
            Self::F64 => 8,
        }
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct FieldSpec {
    pub name: String,
    pub offset: usize,
    pub size: usize,
    pub shape: Vec<usize>,
    pub kind: ScalarKind,
}

#[derive(Clone, Debug, PartialEq)]
pub struct LayoutSpec {
    pub record_size: usize,
    pub fields: Vec<FieldSpec>,
}

fn json_usize(value: &Json, what: &str) -> Result<usize, CoreError> {
    value
        .as_u64()
        .map(|v| v as usize)
        .ok_or_else(|| CoreError::value_error(format!("{what} must be a non-negative integer")))
}

impl LayoutSpec {
    /// Parse and validate a layout descriptor JSON object.
    pub fn from_json(source: &str) -> Result<Self, CoreError> {
        let json: Json = serde_json::from_str(source)
            .map_err(|e| CoreError::value_error(format!("bad layout JSON: {e}")))?;
        let obj = json
            .as_object()
            .ok_or_else(|| CoreError::value_error("layout descriptor must be an object"))?;
        let record_size = json_usize(
            obj.get("record_size")
                .ok_or_else(|| CoreError::value_error("layout needs 'record_size'"))?,
            "record_size",
        )?;
        let fields_json = obj
            .get("fields")
            .and_then(Json::as_array)
            .ok_or_else(|| CoreError::value_error("layout needs a 'fields' array"))?;
        let mut fields = Vec::with_capacity(fields_json.len());
        for field_json in fields_json {
            let field = field_json
                .as_object()
                .ok_or_else(|| CoreError::value_error("field must be an object"))?;
            let name = field
                .get("name")
                .and_then(Json::as_str)
                .ok_or_else(|| CoreError::value_error("field needs a string 'name'"))?
                .to_string();
            if name.is_empty() {
                return Err(CoreError::value_error("field name cannot be empty"));
            }
            let offset = json_usize(
                field
                    .get("offset")
                    .ok_or_else(|| CoreError::value_error("field needs 'offset'"))?,
                "offset",
            )?;
            let size = json_usize(
                field
                    .get("size")
                    .ok_or_else(|| CoreError::value_error("field needs 'size'"))?,
                "size",
            )?;
            let kind = ScalarKind::parse(
                field
                    .get("kind")
                    .and_then(Json::as_str)
                    .ok_or_else(|| CoreError::value_error("field needs a string 'kind'"))?,
            )?;
            let shape = match field.get("shape") {
                Some(shape_json) => {
                    let values = shape_json
                        .as_array()
                        .ok_or_else(|| CoreError::value_error("field 'shape' must be an array"))?;
                    values
                        .iter()
                        .map(|v| json_usize(v, "shape dimension"))
                        .collect::<Result<Vec<_>, _>>()?
                }
                None => Vec::new(),
            };
            let scalar_count: usize = shape.iter().product::<usize>().max(1);
            let expected_size = scalar_count
                .checked_mul(kind.size_bytes())
                .ok_or_else(|| CoreError::value_error("field size overflows"))?;
            if expected_size != size {
                return Err(CoreError::value_error(format!(
                    "field '{name}' has size {size}, expected {expected_size} from shape and kind"
                )));
            }
            if offset + size > record_size {
                return Err(CoreError::value_error(format!(
                    "field '{name}' ends at {}, past record_size {record_size}",
                    offset + size
                )));
            }
            fields.push(FieldSpec {
                name,
                offset,
                size,
                shape,
                kind,
            });
        }
        // Names must be unique.
        for (i, field) in fields.iter().enumerate() {
            if fields[..i].iter().any(|other| other.name == field.name) {
                return Err(CoreError::value_error(format!(
                    "duplicate field name '{}'",
                    field.name
                )));
            }
        }
        // Fields must not overlap.
        let mut sorted: Vec<&FieldSpec> = fields.iter().collect();
        sorted.sort_by_key(|f| f.offset);
        for pair in sorted.windows(2) {
            if pair[0].offset + pair[0].size > pair[1].offset {
                return Err(CoreError::value_error(format!(
                    "fields '{}' and '{}' overlap",
                    pair[0].name, pair[1].name
                )));
            }
        }
        Ok(Self {
            record_size,
            fields,
        })
    }

    /// Generate `const DATA_STRIDE` and `const DATA_OFFSET_*` lines.
    pub fn data_layout_code(&self) -> Result<String, CoreError> {
        if !self.record_size.is_multiple_of(4) {
            return Err(CoreError::value_error(
                "data record size must be a multiple of 4 bytes",
            ));
        }
        let mut lines = vec![format!(
            "const DATA_STRIDE: u32 = {}u;",
            self.record_size / 4
        )];
        for field in &self.fields {
            if !field.offset.is_multiple_of(4) {
                return Err(CoreError::value_error(format!(
                    "data field '{}' offset {} is not a multiple of 4 bytes",
                    field.name, field.offset
                )));
            }
            lines.push(format!(
                "const DATA_OFFSET_{}: u32 = {}u;",
                field.name,
                field.offset / 4
            ));
        }
        Ok(lines.join("\n"))
    }

    /// Generate the WGSL uniform struct members from the descriptor.
    pub fn uniform_block_code(&self) -> Result<String, CoreError> {
        let mut lines = Vec::new();
        for field in &self.fields {
            if field.name.starts_with('_') {
                continue;
            }
            let member_type = |size: usize| -> Result<&'static str, CoreError> {
                match size {
                    1 => Ok("f32"),
                    2 => Ok("vec2f"),
                    3 => Ok("vec3f"),
                    4 => Ok("vec4f"),
                    16 => Ok("mat4x4f"),
                    other => Err(CoreError::value_error(format!(
                        "No room in a block for {}, of {other} floats",
                        field.name
                    ))),
                }
            };
            if field.shape.len() == 2 {
                let count = field.shape[0];
                let size = field.shape[1];
                lines.push(format!(
                    "    {}: array<{}, {}>,",
                    field.name,
                    member_type(size)?,
                    count
                ));
            } else {
                let size = field.shape.first().copied().unwrap_or(1);
                lines.push(format!("    {}: {},", field.name, member_type(size)?));
            }
        }
        Ok(lines.join("\n"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validates_and_generates_codes() {
        let json = r#"{
            "record_size": 28,
            "fields": [
                {"name": "point", "offset": 0, "size": 12, "shape": [3], "kind": "f32"},
                {"name": "rgba", "offset": 12, "size": 16, "shape": [4], "kind": "f32"}
            ]
        }"#;
        let spec = LayoutSpec::from_json(json).unwrap();
        assert_eq!(
            spec.data_layout_code().unwrap(),
            "const DATA_STRIDE: u32 = 7u;\nconst DATA_OFFSET_point: u32 = 0u;\nconst DATA_OFFSET_rgba: u32 = 3u;"
        );
        assert_eq!(
            spec.uniform_block_code().unwrap(),
            "    point: vec3f,\n    rgba: vec4f,"
        );
        let invalid = r#"{"record_size": 12, "fields": [{"name": "x", "offset": 8, "size": 8, "shape": [], "kind": "f64"}]}"#;
        assert!(LayoutSpec::from_json(invalid).is_err());
    }
}
