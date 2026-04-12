-- tags: array, sort, bubble, algorithm
-- desc: Simple bubble sort for demonstration (not for large arrays)

local function bubble_sort(arr)
    if not arr or type(arr) ~= "table" then
        return nil
    end
    local result = {}
    for i = 1, #arr do
        result[i] = arr[i]
    end
    local n = #result
    for i = 1, n do
        for j = 1, n - i do
            if result[j] > result[j + 1] then
                result[j], result[j + 1] = result[j + 1], result[j]
            end
        end
    end
    return result
end

return bubble_sort
