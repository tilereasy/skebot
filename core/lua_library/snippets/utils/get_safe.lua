-- tags: utils, table, safe, get, default
-- desc: Safe table field access with default value

local function get_safe(tbl, key, default)
    if type(tbl) ~= "table" then
        return default
    end
    local val = tbl[key]
    if val == nil then
        return default
    end
    return val
end

return get_safe
