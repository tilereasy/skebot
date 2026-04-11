-- tags: array, map, transform
-- desc: Transform each element of array with a function

local function map(arr, fn)
    local result = {}
    for i = 1, #arr do
        result[i] = fn(arr[i], i)
    end
    return result
end

return map
