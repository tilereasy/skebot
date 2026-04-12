-- tags: math, sum, aggregate, array
-- desc: Calculate sum of all numeric elements in array

local function sum(arr)
    if not arr or type(arr) ~= "table" then
        return 0
    end
    local total = 0
    for i = 1, #arr do
        local v = arr[i]
        if type(v) == "number" then
            total = total + v
        end
    end
    return total
end

return sum
