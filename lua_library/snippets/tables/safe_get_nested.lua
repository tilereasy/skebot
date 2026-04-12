-- tags: table, safe, nested, nil, access
-- desc: Safely read nested field without errors on nil

local function safe_get_nested(tbl, ...)
    local keys = {...}
    local current = tbl
    for _, key in ipairs(keys) do
        if type(current) ~= "table" then
            return nil
        end
        current = current[key]
    end
    return current
end

return safe_get_nested
