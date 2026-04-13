-- tags: math, average, mean, aggregate
-- desc: Calculate arithmetic mean of array with empty array protection

local function average(arr)
    if not arr or type(arr) ~= "table" or #arr == 0 then
        return nil
    end
    local total = 0
    local count = 0
    for i = 1, #arr do
        local v = arr[i]
        if type(v) == "number" then
            total = total + v
            count = count + 1
        end
    end
    if count == 0 then
        return nil
    end
    return total / count
end

return average
