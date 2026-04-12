-- tags: table, flatten, nested, dot
-- desc: Flatten nested table to single-level with dot-notation keys

local function flatten(tbl, prefix, result)
    result = result or {}
    prefix = prefix or ""
    for k, v in pairs(tbl) do
        local key = prefix == "" and tostring(k) or (prefix .. "." .. tostring(k))
        if type(v) == "table" then
            flatten(v, key, result)
        else
            result[key] = v
        end
    end
    return result
end

return flatten
