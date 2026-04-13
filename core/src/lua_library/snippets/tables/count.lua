-- tags: table, count, size, length
-- desc: Count all keys in a table including non-sequential

local function count(tbl)
    local n = 0
    for _ in pairs(tbl) do
        n = n + 1
    end
    return n
end

return count