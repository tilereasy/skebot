-- tags: table, clone, shallow, copy
-- desc: Create shallow copy of a table

local function shallow_clone(tbl)
    if not tbl or type(tbl) ~= "table" then
        return nil
    end
    local result = {}
    for k, v in pairs(tbl) do
        result[k] = v
    end
    return result
end

return shallow_clone
