-- tags: array, dedup, unique, distinct
-- desc: Remove duplicate values from array, preserving order

local function dedup(arr)
    if not arr or type(arr) ~= "table" then
        return {}
    end
    local seen = {}
    local result = {}
    for i = 1, #arr do
        local v = arr[i]
        if not seen[v] then
            seen[v] = true
            result[#result + 1] = v
        end
    end
    return result
end

return dedup
