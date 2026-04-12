-- tags: math, sum, average, mean, statistics
-- desc: Calculate sum and average of number array

local function sum(arr)
    local total = 0
    for i = 1, #arr do
        total = total + arr[i]
    end
    return total
end

local function avg(arr)
    if #arr == 0 then return 0 end
    return sum(arr) / #arr
end

return { sum = sum, avg = avg }