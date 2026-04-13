-- tags: validate, schema, structure, fields, types
-- desc: Validate table against a schema of field names and expected types

local function validate_schema(data, schema)
    local errors = {}
    for field_name, expected_type in pairs(schema) do
        local val = data[field_name]
        if val == nil then
            errors[#errors + 1] = string.format("missing field: %s", field_name)
        elseif type(val) ~= expected_type then
            errors[#errors + 1] = string.format(
                "%s: expected %s, got %s", field_name, expected_type, type(val)
            )
        end
    end
    return #errors == 0, errors
end

return validate_schema
