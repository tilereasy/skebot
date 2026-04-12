-- tags: validate, empty, nil, check
-- desc: Check if value is nil, empty string, or empty table

local function is_empty(val)
    if val == nil then return true end
    if type(val) == "string" and val == "" then return true end
    if type(val) == "table" and next(val) == nil then return true end
    return false
end

return is_empty