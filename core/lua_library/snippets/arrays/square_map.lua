-- tags: array, map, math, transform
-- desc: Square each element in numeric array

local function square_map(arr)
    if not arr or type(arr) ~= "table" then
        return {}
    end
    local result = {}
    for i = 1, #arr do
        local v = arr[i]
        if type(v) == "number" then
            result[i] = v * v
        else
            result[i] = v
        end
    end
    return result
end

return square_map
