-- tags: math, min, max, aggregate, array
-- desc: Find minimum and maximum values in array simultaneously

local function minmax(arr)
    if not arr or type(arr) ~= "table" or #arr == 0 then
        return nil, nil
    end
    local min_val, max_val = nil, nil
    for i = 1, #arr do
        local v = arr[i]
        if type(v) == "number" then
            if min_val == nil or v < min_val then
                min_val = v
            end
            if max_val == nil or v > max_val then
                max_val = v
            end
        end
    end
    return min_val, max_val
end

return minmax
