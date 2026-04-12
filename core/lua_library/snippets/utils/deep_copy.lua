-- tags: utils, table, copy, clone, deep
-- desc: Deep copy a table recursively preserving metatables

local function deep_copy(orig, seen)
    if type(orig) ~= "table" then
        return orig
    end

    seen = seen or {}
    if seen[orig] then
        return seen[orig]
    end

    local copy = {}
    seen[orig] = copy

    for key, val in pairs(orig) do
        copy[deep_copy(key, seen)] = deep_copy(val, seen)
    end

    local mt = getmetatable(orig)
    if mt then
        setmetatable(copy, deep_copy(mt, seen))
    end

    return copy
end

return deep_copy
