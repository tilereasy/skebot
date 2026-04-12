-- tags: array, unique, distinct, deduplicate
-- desc: Remove duplicate values from array

local function unique(arr)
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

return unique