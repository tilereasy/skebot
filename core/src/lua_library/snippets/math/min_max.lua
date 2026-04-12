-- tags: math, min, max, extremes, array
-- desc: Find min and max values in number array

local function find_min(arr)
    if #arr == 0 then return nil end
    local m = arr[1]
    for i = 2, #arr do
        if arr[i] < m then m = arr[i] end
    end
    return m
end

local function find_max(arr)
    if #arr == 0 then return nil end
    local m = arr[1]
    for i = 2, #arr do
        if arr[i] > m then m = arr[i] end
    end
    return m
end

return { min = find_min, max = find_max }