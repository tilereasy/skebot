-- tags: array, sort, quicksort, recursive
-- desc: Quick sort algorithm (recursive)

local function quicksort(arr)
    if not arr or type(arr) ~= "table" or #arr <= 1 then
        return arr or {}
    end
    
    local pivot = arr[math.floor(#arr / 2)]
    local left, right, middle = {}, {}, {}
    
    for i = 1, #arr do
        local v = arr[i]
        if v < pivot then
            table.insert(left, v)
        elseif v > pivot then
            table.insert(right, v)
        else
            table.insert(middle, v)
        end
    end
    
    local sorted_left = quicksort(left)
    local sorted_right = quicksort(right)
    
    local result = {}
    for _, v in ipairs(sorted_left) do table.insert(result, v) end
    for _, v in ipairs(middle) do table.insert(result, v) end
    for _, v in ipairs(sorted_right) do table.insert(result, v) end
    
    return result
end

return quicksort
