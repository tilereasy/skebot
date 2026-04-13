-- tags: array, filter, utils
-- desc: Filter array elements by predicate function

local function filter(arr, predicate)
    local result = {}
    for i = 1, #arr do
        if predicate(arr[i], i) then
            result[#result + 1] = arr[i]
        end
    end
    return result
end

return filter
