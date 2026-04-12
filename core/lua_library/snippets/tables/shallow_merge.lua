-- tags: table, merge, shallow, combine
-- desc: Shallow merge two tables, override wins on conflict

local function shallow_merge(base, override)
    local result = {}
    for k, v in pairs(base or {}) do
        result[k] = v
    end
    for k, v in pairs(override or {}) do
        result[k] = v
    end
    return result
end

return shallow_merge
