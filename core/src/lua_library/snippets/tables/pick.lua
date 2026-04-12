-- tags: table, pick, subset, select
-- desc: Create new table with only specified keys

local function pick(tbl, keys_list)
    local result = {}
    for _, k in ipairs(keys_list) do
        result[k] = tbl[k]
    end
    return result
end

return pick