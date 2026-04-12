-- tags: table, keys, values, extract
-- desc: Extract keys or values from a table as arrays

local function keys(tbl)
    local result = {}
    for k in pairs(tbl) do
        result[#result + 1] = k
    end
    return result
end

local function values(tbl)
    local result = {}
    for _, v in pairs(tbl) do
        result[#result + 1] = v
    end
    return result
end

return { keys = keys, values = values }
