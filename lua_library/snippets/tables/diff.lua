-- tags: table, diff, compare, changes
-- desc: Compare two tables and return added, removed, changed keys

local function diff(old, new)
    local added = {}
    local removed = {}
    local changed = {}

    for k, v in pairs(new) do
        if old[k] == nil then
            added[k] = v
        elseif old[k] ~= v then
            changed[k] = { old = old[k], new = v }
        end
    end

    for k, v in pairs(old) do
        if new[k] == nil then
            removed[k] = v
        end
    end

    return { added = added, removed = removed, changed = changed }
end

return diff
