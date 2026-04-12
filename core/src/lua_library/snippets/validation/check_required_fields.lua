-- tags: validate, required, fields, check
-- desc: Verify all required fields are present in table

local function check_required_fields(tbl, required)
    if type(tbl) ~= "table" or type(required) ~= "table" then
        return false, "invalid arguments"
    end
    local missing = {}
    for _, field in ipairs(required) do
        if tbl[field] == nil then
            table.insert(missing, field)
        end
    end
    if #missing > 0 then
        return false, "missing fields: " .. table.concat(missing, ", ")
    end
    return true, nil
end

return check_required_fields
