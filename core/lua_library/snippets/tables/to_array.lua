-- tags: table, array, keys, values, convert
-- desc: Convert table keys or values to array

local function to_array(tbl, mode)
    if not tbl or type(tbl) ~= "table" then
        return {}
    end
    local result = {}
    if mode == "keys" then
        for k, _ in pairs(tbl) do
            result[#result + 1] = k
        end
    else
        for _, v in pairs(tbl) do
            result[#result + 1] = v
        end
    end
    return result
end

return to_array
